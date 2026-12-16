"""Ishlab chiqarish biznes-logikasi (MoySklad modeli)."""
from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.core.models import now_time
from apps.core.money import convert

from apps.orders.models import apply_order_event

from .models import (Department, ProductionJob, ProductionOrder, ProductionOrderItem, ProductionOrderStage, ProductionTask, StageCompletion,
                     TechCard)

ZERO = Decimal("0")
Q3 = Decimal("0.001")


def _q(v):
    return Decimal(v).quantize(Q3, rounding=ROUND_HALF_UP)


# ------------------------------------------------------------------ yaratish

@transaction.atomic
def create_job_from_techcard(techcard: TechCard, qty, *, materials_warehouse=None, products_warehouse=None,
                             plan_start=None, plan_end=None, production_order=None, branch_id=None, user=None, note="",
                             allow_negative=False):
    qty = Decimal(qty)
    if qty <= 0:
        raise ValidationError("Miqdor musbat bo'lishi kerak")
    if not techcard.process_id or not techcard.process.stages.exists():
        raise ValidationError("Texkartaga bosqichli texjarayon biriktirilmagan")
    job = ProductionJob.objects.create(
        techcard=techcard, qty=qty, materials_warehouse=materials_warehouse, products_warehouse=products_warehouse,
        plan_start=plan_start, plan_end=plan_end, production_order=production_order, branch_id=branch_id,
        order=production_order.client_order if production_order else None, created_by=user, note=note,
        allow_negative=allow_negative,
    )
    for st in techcard.process.stages.select_related("operation"):
        ProductionTask.objects.create(job=job, order=job.order, position=st.position, operation=st.operation,
                                      plan_qty=qty, deadline=plan_end, planned_date=plan_start)
    if job.order_id:
        job.order.on_task_changed()
    return job


def _order_event(order, trigger):
    """Ishlab chiqarishga berildi: bog'langan status bo'lsa — o'shanga, bo'lmasa Yangi → Tasdiqlandi."""
    if apply_order_event(order, trigger):
        return
    if order.status == order.Status.NEW:
        order.status = order.Status.CONFIRMED
        order.save()


@transaction.atomic
def create_job_from_order(order, user=None):
    """Mijoz buyurtmasi (smeta B bloki) asosida topshiriq + materialni rezerv qilish."""
    from apps.warehouse.services import reserve_for_order

    est = order.active_estimate
    if not est or not est.services.exists():
        raise ValidationError("Smetada operatsiyalar (B blok) yo'q")
    job = order.jobs.exclude(status=ProductionJob.Status.CANCELLED).first()
    created = 0
    if job is None:
        job = ProductionJob.objects.create(order=order, qty=order.volume or 1, plan_start=order.production_date,
                                           plan_end=order.plan_date, branch_id=order.branch_id, created_by=user)
    existing = set(ProductionTask.objects.filter(order=order).values_list("operation_id", flat=True))
    services = sorted(est.services.select_related("operation__department"),
                      key=lambda s: (s.operation.department.sequence, s.id))
    for pos, s in enumerate(services):
        if s.operation_id in existing:
            continue
        ProductionTask.objects.create(job=job, order=order, position=pos, operation=s.operation, plan_qty=s.qty,
                                      deadline=order.plan_date, planned_date=order.production_date)
        created += 1
    _order_event(order, "sent_to_production")
    shortages = reserve_for_order(order)
    return job, created, shortages


def order_already_in_production(order):
    """Buyurtma ishlab chiqarishga berilganmi (bekor qilinmagan ishlab chiqarish buyurtmasi yoki topshiriq)."""
    po = order.production_orders.exclude(status=ProductionOrder.Status.CANCELLED).first()
    if po:
        return f"ishlab chiqarish buyurtmasi №{po.code}"
    job = order.jobs.exclude(status=ProductionJob.Status.CANCELLED).first()
    if job:
        return f"topshiriq №{job.number}"
    return None


def _job_from_stages(order, process, stages, *, production_order=None, plan_start=None, plan_end=None, note="", branch_id=None,
                     user=None):
    job = ProductionJob.objects.create(
        order=order, process=process, production_order=production_order,
        qty=(order.volume if order and order.volume else max(st[1] for st in stages)),
        plan_start=plan_start or (order.production_date if order else None),
        plan_end=plan_end or (order.plan_date if order else None),
        branch_id=branch_id, note=note or "", created_by=user)
    for pos, st in enumerate(stages):
        op, q = st[0], st[1]
        t = ProductionTask(job=job, order=order, position=pos, operation=op, plan_qty=q,
                           deadline=plan_end or (order.plan_date if order else None),
                           planned_date=plan_start or (order.production_date if order else None))
        if len(st) > 2:
            t.executor = st[2]  # ish boshlanganda tanlangan bitta xodim
        t.save()
    return job


@transaction.atomic
def production_request_from_process(order, process, stages, *, plan_date=None, note="", user=None):
    """Mahsulotsiz (texkartasiz) buyurtma → ishlab chiqarish buyurtmasi (zayavka) texjarayon bosqichlari va kv bilan.
    Ish "Ishlab chiqarish buyurtmalari"da boshlanadi (topshiriq va bosqichlar o'shanda yaratiladi)."""
    if order.status == order.Status.CANCELLED:
        raise ValidationError("Bekor qilingan buyurtma")
    busy = order_already_in_production(order)
    if busy:
        raise ValidationError(f"Buyurtma allaqachon ishlab chiqarishga berilgan ({busy})")
    stages = [(op, _q(q)) for op, q in stages if q and Decimal(q) > 0]
    if not stages:
        raise ValidationError("Kamida bitta bosqichga miqdor kiriting")
    po = ProductionOrder.objects.create(client_order=order, process=process, plan_date=plan_date or order.plan_date,
                                        branch_id=order.branch_id, created_by=user,
                                        note=note or f"Buyurtma №{order.number} asosida")
    for pos, (op, q) in enumerate(stages):
        ProductionOrderStage.objects.create(production_order=po, operation=op, qty=q, position=pos)
    _order_event(order, "sent_to_production")
    return po


@transaction.atomic
def create_jobs_for_production_order(po: ProductionOrder, *, materials_warehouse=None, products_warehouse=None, user=None,
                                     allow_negative=False):
    if po.status == ProductionOrder.Status.CANCELLED:
        raise ValidationError("Bekor qilingan buyurtma")
    jobs = []
    stages = [(st.operation, st.qty) for st in po.stages.select_related("operation")]
    if stages and not po.jobs.exclude(status=ProductionJob.Status.CANCELLED).exists():
        order = po.client_order
        jobs.append(_job_from_stages(order, po.process, stages, production_order=po, plan_end=po.plan_date,
                                     note=po.note, branch_id=po.branch_id, user=user))
        if order is not None and order.status in (order.Status.NEW, order.Status.CONFIRMED):
            if not apply_order_event(order, "production_started"):
                order.status = order.Status.IN_PRODUCTION
                order.save()
    for item in po.items.select_related("techcard__process"):
        if not item.techcard_id:
            continue
        if po.jobs.filter(techcard=item.techcard).exclude(status=ProductionJob.Status.CANCELLED).exists():
            continue
        jobs.append(create_job_from_techcard(
            item.techcard, item.qty, materials_warehouse=materials_warehouse, products_warehouse=products_warehouse,
            plan_end=po.plan_date, production_order=po, branch_id=po.branch_id, user=user, allow_negative=allow_negative,
        ))
    if jobs and po.status == ProductionOrder.Status.NEW:
        po.status = ProductionOrder.Status.IN_PROGRESS
        po.save(update_fields=["status", "updated_at"])
    return jobs


# ------------------------------------------------------------------ materiallar

def techcard_requirements(job, task=None, qty=None):
    """Texkarta bo'yicha material ehtiyoji: [(material, miqdor)].
    task berilsa — faqat shu bosqichda sarflanadiganlar (bog'lanmaganlari — birinchi bosqichda)."""
    tc = job.techcard
    out_qty = tc.output_qty or Decimal("1")
    k = Decimal(qty if qty is not None else job.qty) / out_qty
    loaded = lambda obj, name: name in getattr(obj, "_prefetched_objects_cache", {})  # noqa: E731 — ro'yxatda oldindan yuklangan
    if loaded(job, "tasks"):
        first_pos = min((t.position for t in job.tasks.all()), default=None)
    else:
        first_pos = job.tasks.order_by("position", "id").values_list("position", flat=True).first()
    rows = []
    for m in tc.materials.all() if loaded(tc, "materials") else tc.materials.select_related("material"):
        if task is not None:
            bound_here = m.operation_id == task.operation_id
            unbound_first = m.operation_id is None and task.position == first_pos
            if not (bound_here or unbound_first):
                continue
        rows.append((m.material, _q(m.qty * k)))
    return rows


def task_materials_plan(task, qty=None):
    """Shu bosqichning (qolgan) hajmi uchun sarflanadigan materiallar: [(material, miqdor)]."""
    qty = task.remaining if qty is None else Decimal(qty)
    job = task.job
    if job and job.techcard_id:
        return techcard_requirements(job, task=task, qty=qty)
    if task.order_id and task.plan_qty:
        first = ProductionTask.objects.filter(order=task.order).order_by("position", "id").first()
        est = task.order.active_estimate
        if first and first.pk == task.pk and est:
            k = qty / task.plan_qty
            return [(m.material, _q(m.qty_with_waste * k)) for m in est.materials.select_related("material")]
    return []


def task_shortages(task):
    """Bosqichni boshlashdan oldin: faqat shu ish uchun yetishmaydigan materiallar.
    Sozlamada "material yetishmasa ham ishlab chiqarish" yoqilgan bo'lsa — tekshirilmaydi."""
    from apps.core.models import SystemSettings
    from apps.warehouse.models import Stock

    job = task.job
    if (job and job.allow_negative) or SystemSettings.load().production_without_stock:
        return []
    need = {}
    for mat, q in task_materials_plan(task):
        if q > 0 and mat.is_stocked:
            need.setdefault(mat.id, [mat, ZERO])[1] += q
    rows = []
    for mat, q in need.values():
        st = Stock.objects.filter(material=mat)
        if job and job.materials_warehouse_id:
            st = st.filter(warehouse_id=job.materials_warehouse_id)
        avail = sum((s.qty for s in st), ZERO)
        if avail < q:
            rows.append({"material_id": mat.id, "material": mat.name, "unit": mat.get_unit_display(),
                         "need": f"{_q(q).normalize():f}", "available": f"{_q(max(ZERO, avail)).normalize():f}",
                         "shortage": f"{_q(q - max(ZERO, avail)).normalize():f}"})
    return rows


def job_materials(job):
    """Topshiriq materiallari: reja (me'yor), sarflangan, ombordagi mavjud."""
    from apps.warehouse.models import Stock, StockMove

    if job.techcard_id:
        plan = techcard_requirements(job)
    elif job.order_id and job.order.active_estimate:
        k = Decimal("1")
        plan = [(m.material, _q(m.qty_with_waste * k)) for m in job.order.active_estimate.materials.select_related("material")]
    else:
        plan = []
    spent = dict(
        StockMove.objects.filter(job=job, type=StockMove.Type.OUT).values_list("material_id").annotate(s=Sum("qty"))
    )
    if job.order_id:
        for mid, s in StockMove.objects.filter(order=job.order, type=StockMove.Type.OUT, job__isnull=True) \
                .values_list("material_id").annotate(s=Sum("qty")):
            spent[mid] = spent.get(mid, ZERO) + s
    rows = []
    for mat, need in plan:
        stock = Stock.objects.filter(material=mat)
        if job.materials_warehouse_id:
            stock = stock.filter(warehouse_id=job.materials_warehouse_id)
        available = sum((s.available for s in stock), ZERO)
        used = spent.get(mat.id, ZERO)
        rows.append({
            "material_id": mat.id, "material": mat.name, "unit": mat.get_unit_display(),
            "need": str(need), "spent": str(_q(used)), "remaining": str(max(ZERO, _q(need - used))),
            "available": str(_q(available)), "shortage": str(max(ZERO, _q(need - used - available))),
        })
    return rows


def _issue(material, qty, *, job, order=None, warehouse=None, date=None, time=None, user=None, note=""):
    from apps.warehouse.models import Reservation, Stock, StockMove
    from apps.warehouse.services import post_move

    if qty <= 0 or not material.is_stocked:
        return None
    wh = warehouse
    if wh is None and order is not None:
        res = Reservation.objects.filter(order=order, material=material, qty__gt=0).select_related("warehouse").first()
        wh = res.warehouse if res else None
    from apps.core.models import SystemSettings

    cfg = SystemSettings.load()
    allow = bool(job and job.allow_negative) or cfg.allow_negative_stock or cfg.production_without_stock
    if wh is None:
        st = Stock.objects.filter(material=material, qty__gt=0).select_related("warehouse").order_by("-qty").first()
        wh = st.warehouse if st else None
    if wh is None and allow:
        from apps.warehouse.services import default_warehouse

        st = Stock.objects.filter(material=material).select_related("warehouse").order_by("-qty").first()
        wh = st.warehouse if st else default_warehouse()
    if wh is None:
        raise ValidationError(f"{material.name}: omborda qoldiq yo'q")
    return post_move(StockMove(date=date or timezone.localdate(), time=time or now_time(), type=StockMove.Type.OUT, material=material,
                               warehouse=wh, qty=qty, order=order, job=job, created_by=user, note=note), allow_negative=allow)


def material_moves():
    """Ishlab chiqarishga berilgan materiallar harakatlari: chiqim (OUT) va omborga qaytarish (IN, is_return)."""
    from apps.warehouse.models import StockMove

    return StockMove.objects.filter(sale__isnull=True).filter(Q(type=StockMove.Type.OUT) | Q(type=StockMove.Type.IN, is_return=True))


def order_material_moves(order):
    """Shu buyurtmaga berilgan materiallar (material_moves)."""
    return material_moves().filter(
        Q(order=order) | Q(job__order=order) | Q(job__production_order__client_order=order))


def net_issued(moves):
    """{material_id: {"qty", "moves"}} — berilgan minus qaytarilgan."""
    from apps.warehouse.models import StockMove

    out = {}
    for mv in moves:
        r = out.setdefault(mv.material_id, {"qty": ZERO, "moves": []})
        r["qty"] += mv.qty if mv.type == StockMove.Type.OUT else -mv.qty
        r["moves"].append(mv)
    return out


def _return(material, qty, *, job=None, order=None, warehouse=None, date=None, time=None, user=None, note=""):
    """Berilgan materialni omborga qaytarish: berilganidan ko'p qaytarib bo'lmaydi, narx — berilgan o'rtacha narx."""
    from apps.warehouse.models import StockMove
    from apps.warehouse.services import default_warehouse, post_move

    qty = _q(qty)
    if qty <= 0 or not material.is_stocked:
        return None
    if order is None and job is not None:
        order = job.order or (job.production_order.client_order if job.production_order_id else None)
    if order is not None:
        moves = order_material_moves(order).filter(material=material)
    else:
        moves = StockMove.objects.filter(job=job, material=material, sale__isnull=True).filter(
            Q(type=StockMove.Type.OUT) | Q(type=StockMove.Type.IN, is_return=True))
    moves = list(moves.order_by("date", "id"))
    given = sum((m.qty if m.type == StockMove.Type.OUT else -m.qty for m in moves), ZERO)
    if qty > given:
        raise ValidationError(f"{material.name}: berilgani {given.normalize():f} — undan ko'p qaytarib bo'lmaydi")
    outs = [m for m in moves if m.type == StockMove.Type.OUT]
    oq = sum((m.qty for m in outs), ZERO)
    price = (sum((m.qty * m.price for m in outs), ZERO) / oq) if oq else ZERO
    wh = warehouse or (outs[-1].warehouse if outs else None) or default_warehouse()
    return post_move(StockMove(date=date or timezone.localdate(), time=time or now_time(), type=StockMove.Type.IN, material=material, warehouse=wh,
                               qty=qty, price=price, order=order, job=job, is_return=True, created_by=user,
                               note=note or "Omborga qaytarildi"))


def _order_jobs(order):
    return ProductionJob.objects.filter(Q(order=order) | Q(production_order__client_order=order)).exclude(
        status=ProductionJob.Status.CANCELLED).exclude(techcard__isnull=False).distinct()


def estimate_progress(order):
    """Smeta materiallari qancha berilishi kerak: ish (texkartasiz topshiriq) boshlangan bo'lsa — to'liq (1).
    Material "berildi" bosqich bajarilishiga bog'lanmaydi; boshlanmagan bo'lsa — None."""
    return Decimal("1") if _order_jobs(order).exists() else None


def is_extra_move(mv):
    """Smetadan tashqari harakat: bosqichda "qo'shimcha", buyurtmadan qo'lda berilgan yoki ularning qaytarilishi."""
    from apps.warehouse.models import StockMove

    return mv.job_id is None or "qo'shimcha" in mv.note or (mv.type == StockMove.Type.IN and "smeta" not in mv.note)


def prelink_cover(order, data=None):
    """Qo'lda topshiriq (T-…) buyurtmaga bog'lanishidan OLDIN berilgan materialning smetani qoplaydigan qismi:
    {material_id: miqdor}. Shu qism qayta chiqim qilinmaydi va tannarxga ikki marta qo'shilmaydi.
    data — CostingData (order ham shu bilan yuklangan bo'lishi kerak)."""
    from apps.orders.costing_data import CostingData
    from apps.warehouse.models import StockMove

    if data is None:
        order, data = CostingData.single(order)
    linked = {po.id: po.linked_at for po in order.production_orders.all() if po.manual_number is not None and po.linked_at}
    actives = [e for e in order.estimates.all() if e.is_active] if linked else []
    if not actives:
        return {}
    pre, extra, target = {}, {}, {}
    for m in max(actives, key=lambda e: e.version).materials.all():
        if m.material.is_stocked:
            target[m.material_id] = target.get(m.material_id, ZERO) + _q(m.qty_with_waste)
    for mv in data.moves(order):
        q = mv.qty if mv.type == StockMove.Type.OUT else -mv.qty
        mid = mv.material_id
        if is_extra_move(mv):
            extra[mid] = extra.get(mid, ZERO) + q
            at = linked.get(mv.job.production_order_id) if mv.job_id else None
            if at and mv.created_at <= at:
                pre[mid] = pre.get(mid, ZERO) + q
    out = {}
    for mid, q in pre.items():  # avval ishlatilgani qoplaydi; smeta kamaysa keyin chiqarilgani omborga qaytadi
        cover = min(q, extra.get(mid, ZERO), target.get(mid, ZERO))
        if cover > 0:
            out[mid] = cover
    return out


def _estimate_moves(order):
    """Smeta bo'yicha berilgan harakatlar: texkartasiz ish chiqimi (qo'shimchasiz) va smeta qaytarishlari."""
    from apps.warehouse.models import StockMove

    out = []
    for mv in order_material_moves(order).filter(job__isnull=False, job__techcard__isnull=True):
        if mv.type == StockMove.Type.OUT and "qo'shimcha" not in mv.note:
            out.append(mv)
        elif mv.type == StockMove.Type.IN and "smeta" in mv.note:
            out.append(mv)
    return out


def estimate_material_diff(order):
    """{material_id: (target, given)} — smeta bo'yicha shu paytgacha berilishi kerak va berilgani."""
    from apps.warehouse.models import StockMove

    prog = estimate_progress(order)
    if prog is None:
        return {}
    est = order.active_estimate
    target = {}
    if est:
        for m in est.materials.select_related("material"):
            if m.material.is_stocked:
                target[m.material_id] = target.get(m.material_id, ZERO) + _q(m.qty_with_waste * prog)
    given = {}
    for mv in _estimate_moves(order):
        given[mv.material_id] = given.get(mv.material_id, ZERO) + (mv.qty if mv.type == StockMove.Type.OUT else -mv.qty)
    for mid, q in prelink_cover(order).items():
        given[mid] = given.get(mid, ZERO) + q
    return {mid: (target.get(mid, ZERO), given.get(mid, ZERO)) for mid in set(target) | set(given)}


def sync_estimate_materials(order, *, job=None, date=None, time=None, user=None):
    """Smeta materiallarini bajarilgan ulushga tenglaydi: kam berilgani — chiqim, ortig'i (smeta kamaygan) — qaytarish."""
    from apps.warehouse.models import Material

    diff = estimate_material_diff(order)
    if not diff:
        return 0
    if job is None:
        job = _order_jobs(order).order_by("id").first()
    n = 0
    for mid, (target, given) in diff.items():
        d = _q(target - given)
        if d == 0:
            continue
        mat = Material.objects.get(pk=mid)
        if d > 0:
            _issue(mat, d, job=job, order=order, warehouse=job.materials_warehouse if job else None, date=date, time=time, user=user,
                   note=f"Buyurtma №{order.number} · smeta bo'yicha")
        else:
            _return(mat, -d, job=job, order=order, date=date, time=time, user=user,
                    note=f"Buyurtma №{order.number} · smeta bo'yicha qaytarildi")
        n += 1
    return n


# ------------------------------------------------------------------ bajarish

def _job_cost(job, currency, on_date):
    """Topshiriq bo'yicha haqiqiy xarajat (material chiqimlari + ishbay haq) berilgan valyutada."""
    from apps.hr.models import PieceworkEntry
    from apps.warehouse.models import StockMove

    total = ZERO
    for mv in StockMove.objects.filter(job=job, type=StockMove.Type.OUT):
        total += convert(mv.qty * mv.price, mv.currency, currency, mv.date)
    for mv in StockMove.objects.filter(job=job, type=StockMove.Type.IN, is_return=True):
        total -= convert(mv.qty * mv.price, mv.currency, currency, mv.date)
    labor = PieceworkEntry.objects.filter(task__job=job).aggregate(s=Sum("amount"))["s"] or ZERO
    total += convert(labor, "UZS", currency, on_date)
    return total


@transaction.atomic
def complete_stage(task, qty, *, defect_qty=ZERO, employee=None, date=None, time=None, user=None, note="", extra_materials=None):
    """extra_materials: [(Material, qty)] — texkartadan tashqari sarflangan qo'shimcha materiallar."""
    sync_est = False
    from apps.hr.models import PieceworkEntry
    from apps.warehouse.models import StockMove
    from apps.warehouse.services import post_move

    task = ProductionTask.objects.select_for_update().get(pk=task.pk)
    qty = _q(qty)
    date, time = date or timezone.localdate(), time or now_time()
    if qty <= 0:
        raise ValidationError("Miqdor musbat bo'lishi kerak")
    if qty > task.remaining + Q3:
        raise ValidationError(f"Bosqichda qolgan miqdor: {task.remaining.normalize():f}")
    job = task.job
    if job and job.status == ProductionJob.Status.CANCELLED:
        raise ValidationError("Topshiriq bekor qilingan")
    # ketma-ketlik: oldingi bosqich yetarli bajarilgan bo'lishi kerak (barcha topshiriqlarda)
    if job:
        prev = job.tasks.filter(position__lt=task.position).order_by("-position", "-id").first()
        if prev and prev.done_qty < task.done_qty + qty:
            raise ValidationError(f"Oldingi bosqich ({prev.operation.name}) faqat {prev.done_qty.normalize():f} bajarilgan")

    tag = f"Topshiriq №{job.number} · {task.operation.name}" if job else task.operation.name
    # 1) materiallar chiqimi
    if job and job.techcard_id:
        for mat, need in techcard_requirements(job, task=task, qty=qty):
            _issue(mat, need, job=job, order=job.order, warehouse=job.materials_warehouse, date=date, time=time, user=user, note=tag)
    elif task.order_id:
        est = task.order.active_estimate
        if job is not None:
            first = job.tasks.order_by("position", "id").first()
            firsts = [j.tasks.order_by("position", "id").first() for j in
                      ProductionJob.objects.filter(order=task.order).exclude(status=ProductionJob.Status.CANCELLED)]
            total = sum((f.plan_qty for f in firsts if f is not None), ZERO) or task.plan_qty
        else:
            first = ProductionTask.objects.filter(order=task.order).order_by("position", "id").first()
            total = task.plan_qty
        if first and first.pk == task.pk and est and total:
            sync_est = True  # bosqich saqlangach — smeta materiallari bajarilgan ulushgacha to'ldiriladi

    for mat, q in extra_materials or []:
        q = _q(q)
        if q > 0:
            _issue(mat, q, job=job, order=job.order if job else task.order,
                   warehouse=job.materials_warehouse if job else None, date=date, time=time, user=user, note=f"{tag} · qo'shimcha")
        elif q < 0:  # ortib qolgani omborga qaytariladi
            _return(mat, -q, job=job, order=(job.order if job else None) or task.order,
                    warehouse=job.materials_warehouse if job else None, date=date, time=time, user=user, note=f"{tag} · qaytarildi")

    # 2) ishbay haq — bosqichga biriktirilgan xodimga (biriktirilmagan bo'lsa — ko'rsatilgan ijrochiga)
    # ijrochi: ish boshlanganda tanlangan bitta xodim — haq avtomatik shunga; tanlanmagan (eski) topshiriqda:
    # ko'rsatilgan xodim, ko'rsatilmasa — yagona biriktirilgan
    # bir topshiriqni bir necha xodim qismlab bajarishi mumkin: har bir qism haqi shu qismni bajarganga yoziladi.
    # oldindan tanlangan ijrochi — faqat sukut (xodim ko'rsatilmasa)
    if employee is None and task.executor_id:
        if not task.executor.is_active:
            raise ValidationError(f"Ijrochi {task.executor.full_name} ishdan ketgan — bajargan xodimni tanlang")
        employee = task.executor
    if employee is not None and not employee.is_active:
        raise ValidationError(f"{employee.full_name} ishdan ketgan — bajargan xodimni tanlang")
    if employee is None:
        assigned = ([e for e in task.employees.all() if e.is_active] or [e for e in task.operation.employees.all() if e.is_active])
        if len(assigned) == 1:
            employee = assigned[0]
        elif len(assigned) > 1:
            raise ValidationError("Ijrochini tanlang: " + ", ".join(e.full_name for e in assigned))
        elif task.operation.employee_id:
            employee = task.operation.employee
    rate = task.operation.piece_rate or ZERO
    amount = ZERO
    if employee is not None and rate:
        pw = PieceworkEntry.objects.create(employee=employee, task=task, date=date, time=time, qty=qty, rate=rate)
        amount = pw.amount
    StageCompletion.objects.create(task=task, date=date, time=time, qty=qty, defect_qty=defect_qty, employee=employee,
                                   piece_rate=rate if employee else ZERO, amount=amount, note=note, created_by=user)

    # 3) bosqich holati
    task.done_qty += qty
    task.defect_qty += Decimal(defect_qty or 0)
    task.started_at = task.started_at or timezone.now()
    if task.remaining <= 0:
        task.status = ProductionTask.Status.DONE
        task.finished_at = timezone.now()
    elif task.status in (ProductionTask.Status.WAITING, ProductionTask.Status.BLOCKED, ProductionTask.Status.PAUSED):
        task.status = ProductionTask.Status.IN_PROGRESS
    task.blocked_reason = ""
    task.save()
    if sync_est:
        sync_estimate_materials(task.order, job=job, date=date, time=time, user=user)

    # 4) oxirgi bosqich → mahsulot omborga (texkarta topshiriqlari)
    if job and job.techcard_id:
        last = job.tasks.order_by("-position", "-id").first()
        if last.pk == task.pk:
            product = job.techcard.product
            wh = job.products_warehouse or job.materials_warehouse
            if wh is None:
                raise ValidationError("Mahsulot ombori tanlanmagan")
            value = _job_cost(job, product.currency, date) - job.capitalized
            price = (value / qty) if qty else ZERO
            post_move(StockMove(date=date, time=time, type=StockMove.Type.IN, material=product, warehouse=wh, qty=qty,
                                price=max(price, ZERO), job=job, created_by=user, note=f"Topshiriq №{job.number}: tayyor mahsulot"))
            job.produced_qty += qty
            job.capitalized += max(value, ZERO)
            job.save(update_fields=["produced_qty", "capitalized", "updated_at"])

    if task.order_id:
        task.order.on_task_changed()
    if job:
        refresh_job_status(job)
    return task


def refresh_job_status(job):
    tasks = list(job.tasks.all())
    if not tasks or job.status == ProductionJob.Status.CANCELLED:
        return
    new = job.status
    if all(t.status == ProductionTask.Status.DONE for t in tasks):
        new = ProductionJob.Status.DONE
    elif any(t.done_qty > 0 or t.status != ProductionTask.Status.WAITING for t in tasks):
        new = ProductionJob.Status.IN_PROGRESS
    if new != job.status:
        job.status = new
        if new == ProductionJob.Status.IN_PROGRESS and not job.started_at:
            job.started_at = timezone.now()
        if new == ProductionJob.Status.DONE:
            job.finished_at = timezone.now()
        job.save(update_fields=["status", "started_at", "finished_at", "updated_at"])
    po = job.production_order
    if po and po.status != ProductionOrder.Status.CANCELLED:
        statuses = set(po.jobs.exclude(status=ProductionJob.Status.CANCELLED).values_list("status", flat=True))
        all_given = all(item_started_qty(it) >= Decimal(it.qty) for it in po.items.all())
        target = (ProductionOrder.Status.DONE if statuses == {ProductionJob.Status.DONE} and all_given
                  else ProductionOrder.Status.IN_PROGRESS)
        if po.status != target:
            po.status = target
            po.save(update_fields=["status", "updated_at"])


@transaction.atomic
def cancel_job(job):
    if job.status == ProductionJob.Status.DONE:
        raise ValidationError("Bajarilgan topshiriqni bekor qilib bo'lmaydi")
    if job.tasks.filter(done_qty__gt=0).exists():
        raise ValidationError("Bosqichlar bajarilgan — bekor qilib bo'lmaydi")
    job.status = ProductionJob.Status.CANCELLED
    job.save(update_fields=["status", "updated_at"])
    job.tasks.all().delete()
    return job


def techcard_cost(techcard):
    """Texkarta bo'yicha rejaviy tannarx (1 birlik mahsulot uchun), mahsulot valyutasida."""
    cur = techcard.product.currency
    out = techcard.output_qty or Decimal("1")
    mat = ZERO
    for m in techcard.materials.select_related("material").prefetch_related("material__stocks"):
        stocks = [s for s in m.material.stocks.all() if s.qty > 0]
        q = sum((s.qty for s in stocks), ZERO)
        unit = (sum((s.qty * s.avg_cost for s in stocks), ZERO) / q) if q else m.material.purchase_price
        mat += convert(m.qty * unit, m.material.currency, cur)
    labor = ZERO
    if techcard.process_id:
        for st in techcard.process.stages.select_related("operation"):
            labor += convert(st.operation.piece_rate, "UZS", cur) * out
    extra = Decimal(techcard.extra_cost or 0)
    return {"materials": (mat / out).quantize(Decimal("0.01")), "labor": (labor / out).quantize(Decimal("0.01")),
            "extra": (extra / out).quantize(Decimal("0.01")),
            "total": ((mat + labor + extra) / out).quantize(Decimal("0.01")), "currency": cur}


def production_order_requirements(po: ProductionOrder, warehouse=None):
    """Ishni boshlashdan oldin: texkartalar bo'yicha material ehtiyoji va tanlangan ombordagi mavjud qoldiq."""
    from apps.warehouse.models import Stock

    need = {}
    for item in po.items.select_related("techcard__product"):
        tc = item.techcard
        if tc is None:
            continue
        k = Decimal(item.qty) / (tc.output_qty or Decimal("1"))
        for m in tc.materials.select_related("material"):
            if not m.material.is_stocked:
                continue
            row = need.setdefault(m.material_id, {"material": m.material, "need": ZERO})
            row["need"] += _q(m.qty * k)
    rows = []
    for mid, r in need.items():
        qs = Stock.objects.filter(material_id=mid)
        if warehouse is not None:
            qs = qs.filter(warehouse=warehouse)
        have = sum((s.qty - s.reserved for s in qs), ZERO)
        short = max(ZERO, r["need"] - have)
        rows.append({"material": mid, "name": r["material"].name, "unit": r["material"].get_unit_display(),
                     "need": str(r["need"]), "available": str(have), "shortage": str(short)})
    rows.sort(key=lambda x: (-Decimal(x["shortage"]), x["name"]))
    return rows


def active_jobs(item):
    """Pozitsiya zayavkasining bekor qilinmagan topshiriqlari — ro'yxatda oldindan yuklangan bo'lsa, aks holda None."""
    po = item._state.fields_cache.get("production_order")
    if po is None or "jobs" not in getattr(po, "_prefetched_objects_cache", {}):
        return None
    return [j for j in po.jobs.all() if j.status != ProductionJob.Status.CANCELLED]


def item_started_qty(item):
    """Pozitsiyadan ishlab chiqarishga berilgan miqdor (bekor qilinmagan topshiriqlar)."""
    loaded = active_jobs(item)
    if loaded is not None:
        return _q(sum((j.qty for j in loaded if j.po_item_id == item.pk or (
            item.techcard_id and j.po_item_id is None and j.techcard_id == item.techcard_id)), ZERO))
    jobs = ProductionJob.objects.filter(production_order_id=item.production_order_id).exclude(status=ProductionJob.Status.CANCELLED)
    linked = jobs.filter(po_item=item).aggregate(s=Sum("qty"))["s"] or ZERO
    if item.techcard_id:  # eski topshiriqlar (pozitsiyaga bog'lanmagan) — texkarta bo'yicha
        legacy = jobs.filter(po_item__isnull=True, techcard_id=item.techcard_id).aggregate(s=Sum("qty"))["s"] or ZERO
        linked += legacy
    return _q(linked)


def order_works(order, data, plan=True):
    """Buyurtmaning ish jarayonlari (bosqichlar), so'mda: bajarilgani — yozilgan haq, qolgani — miqdor × bosqich stavkasi.
    Hali boshlanmagan maydonlar (ПВХ ...) — maydonga biriktirilgan texjarayon bo'yicha. plan=False (sotilgan) — faqat haqiqiysi.
    data — CostingData. Qaytaradi: (qatorlar, texjarayoni noma'lum — hisobga kirmagan ishlar)."""
    from apps.orders.services import order_production_fields

    rows, missing = [], []

    def add(work, op, qty, done, fact, planned, started=True):
        rows.append({"work": work, "operation": op.name, "unit": op.get_unit_display(), "qty": qty, "done": done,
                     "rate": op.piece_rate or ZERO, "fact": fact, "planned": planned, "amount": fact + planned, "started": started})

    for t in sorted(order.tasks.all(), key=lambda x: (x.job_id or 0, x.position, x.id)):
        if t.job_id and (t.job.techcard_id or t.job.status == ProductionJob.Status.CANCELLED):
            continue  # texkarta topshirig'i — mahsulot tannarxida
        item = t.job.po_item if t.job_id else None
        fact = sum((p.amount for p in data.task_pieces(t)), ZERO)
        left = max(ZERO, t.plan_qty - t.done_qty) if plan and t.status != ProductionTask.Status.DONE else ZERO
        add(item.name if item is not None else "", t.operation, t.plan_qty, t.done_qty, fact, left * (t.operation.piece_rate or ZERO))
    if not plan or order.status == order.Status.CANCELLED:
        return rows, missing
    # hali ishga berilmagan miqdor
    fields = {f.key: f for f in data.production_fields}
    by_name = {f.name: f for f in fields.values()}
    todo = []
    pos = [po for po in order.production_orders.all() if po.status != ProductionOrder.Status.CANCELLED]
    for po in pos:
        for it in po.items.all():
            if it.techcard_id or it.product_id or it.order_item_id:
                continue
            left = max(ZERO, _q(Decimal(it.qty) - data.started_qty(it)))
            f = fields.get(it.field_key) or by_name.get(it.name)
            if left > 0:
                todo.append((it.name, left, it.process or (f.process if f else None)))
    if not pos and not rows:
        todo = [(f.name, q, f.process) for f, q in order_production_fields(order, fields=data.production_fields) or []]
    for name, left, process in todo:
        stages = data.stages(process) if process is not None and process.is_active else []
        if not stages:
            missing.append(f"{name}: {left.normalize():f} m²")
        for st in stages:
            add(name, st.operation, left, ZERO, ZERO, left * (st.operation.piece_rate or ZERO), started=False)
    return rows, missing


@transaction.atomic
def start_production_items(po, rows, *, materials_warehouse=None, products_warehouse=None, user=None, allow_negative=False):
    """Ishni boshlash — tanlangan pozitsiyalardan tanlangan miqdorda (qolgani keyin beriladi).
    rows: [{"item": ProductionOrderItem, "qty": Decimal, "process": TechProcess|None, "stages": [(Operation, qty)]}]"""
    if po.status in (ProductionOrder.Status.CANCELLED, ProductionOrder.Status.DONE):
        raise ValidationError("Bu ishlab chiqarish buyurtmasi yopilgan")
    if not rows:
        raise ValidationError("Kamida bitta pozitsiyani tanlang")
    order = po.client_order
    jobs = []
    for r in rows:
        item, qty = r["item"], _q(r["qty"])
        if qty <= 0:
            continue
        left = _q(Decimal(item.qty) - item_started_qty(item))
        label = item.name or (item.product.name if item.product_id else (item.techcard.product.name if item.techcard_id else "—"))
        if qty > left + Q3:
            raise ValidationError(f"{label}: berish mumkin bo'lgan qoldiq {left.normalize():f}")
        if item.techcard_id:
            job = create_job_from_techcard(item.techcard, qty, materials_warehouse=materials_warehouse,
                                           products_warehouse=products_warehouse, plan_end=po.plan_date, production_order=po,
                                           branch_id=po.branch_id, user=user, allow_negative=allow_negative)
        else:
            stages = [(st[0], _q(st[1]), st[2] if len(st) > 2 else None) for st in (r.get("stages") or [])
                      if st[1] and Decimal(st[1]) > 0]
            if not stages:
                raise ValidationError(f"{label}: texjarayonni tanlang va kamida bitta bosqichga miqdor kiriting")
            job = _job_from_stages(order, r.get("process"), stages, production_order=po, plan_end=po.plan_date,
                                   note=label, branch_id=po.branch_id, user=user)
            job.qty = qty
        job.po_item = item
        job.save(update_fields=["po_item", "qty", "updated_at"])
        jobs.append(job)
    if not jobs:
        raise ValidationError("Miqdor kiriting")
    if po.status == ProductionOrder.Status.NEW:
        po.status = ProductionOrder.Status.IN_PROGRESS
        po.save(update_fields=["status", "updated_at"])
    if order is not None and order.status in (order.Status.NEW, order.Status.CONFIRMED):
        if not apply_order_event(order, "production_started"):
            order.status = order.Status.IN_PRODUCTION
            order.save()
    order = po.client_order
    if order is not None and jobs:
        try:  # smeta materiallari darhol to'liq beriladi; omborda yetmasa — birinchi bosqichda qayta uriniladi
            with transaction.atomic():
                sync_estimate_materials(order, job=jobs[0], user=user)
        except ValidationError:
            pass
    return jobs


def prefetched_techcard(order, product_id):
    """order_techcard bilan bir xil, lekin oldindan yuklangan zayavkalardan (CostingData)."""
    items = [it for po in order.production_orders.all() if po.status != ProductionOrder.Status.CANCELLED
             for it in po.items.all() if it.techcard_id and it.techcard.product_id == product_id]
    return min(items, key=lambda it: it.id).techcard if items else None


def order_techcard(order, product_id):
    """Texkarta endi yangi ishlarda qo'llanmaydi: faqat zayavkasi texkarta bilan ochilgan eski buyurtmalar uchun."""
    if not product_id:
        return None
    item = (ProductionOrderItem.objects.filter(production_order__client_order=order, techcard__product_id=product_id)
            .exclude(production_order__status=ProductionOrder.Status.CANCELLED).select_related("techcard").order_by("id").first())
    return item.techcard if item else None


def stage_department(name):
    """Bosqichning ichki bo'limi (status, dashboard va hisobotlar uchun) — bosqich bilan birga o'zi yaratiladi."""
    from django.db.models import Max

    dep = Department.objects.filter(name=name).first()
    if dep is not None and not dep.is_production:  # shu nomli umumiy (xodimlar) bo'limi bor — aralashtirmaymiz
        name = f"{name[:80]} (bosqich)"
        dep = Department.objects.filter(name=name).first()
    if dep is None:
        seq = (Department.objects.aggregate(m=Max("sequence"))["m"] or 0) + 10
        dep = Department.objects.create(name=name, sequence=seq, is_production=True)
    return dep


def rename_stage_department(operation, old_name):
    """Bosqich nomi o'zgarsa — faqat shu bosqichga tegishli (nomi bir xil) bo'lim nomi ham o'zgaradi."""
    dep = operation.department
    if operation.name == old_name or dep.name != old_name or dep.operations.exclude(pk=operation.pk).exists():
        return
    if not Department.objects.filter(name=operation.name).exclude(pk=dep.pk).exists():
        dep.name = operation.name
        dep.save(update_fields=["name"])


def drop_empty_stage_department(dep):
    """Bosqich o'chirilgach: bo'limga hech narsa (xodim, topshiriq, status, KPI ...) bog'lanmagan bo'lsa — o'chiriladi."""
    if not dep.is_production:
        return
    for rel in dep._meta.related_objects:
        if rel.related_model._base_manager.filter(**{rel.field.name: dep}).exists():
            return
    dep.delete()


def sync_stage_employees(operation, before):
    """Bosqich xodimlari o'zgarsa — tugamagan topshiriqlarga ham: yangisi qo'shiladi, olib tashlangani chiqariladi.
    Ijrochisi tanlangan topshiriqlar o'zgarmaydi."""
    now = set(operation.employees.values_list("id", flat=True))
    added, removed = now - before, before - now
    if not added and not removed:
        return
    tasks = (ProductionTask.objects.filter(operation=operation, executor__isnull=True).exclude(status=ProductionTask.Status.DONE)
             .exclude(job__status=ProductionJob.Status.CANCELLED))
    for t in tasks:
        if added:
            t.employees.add(*added)
        if removed:
            t.employees.remove(*removed)


@transaction.atomic
def save_manual_order(po, values, *, user=None, **attrs):
    """Qo'lda topshiriq (T-1, T-2 ...): buyurtmasiz, faqat ishlab chiqarish maydonlari. values: {maydon kaliti: kv}.
    po=None — yangi; aks holda boshlanmagan topshiriqni tahrirlash."""
    from django.db.models import Max

    from apps.core.models import CustomField

    fields = list(CustomField.objects.filter(entity=CustomField.Entity.ORDER, production=True).order_by("position", "id"))
    known = {f.key for f in fields}
    if not isinstance(values, dict) or set(values) - known:
        raise ValidationError("Noma'lum ishlab chiqarish maydoni")
    rows = []
    for f in fields:
        raw = str(values.get(f.key) or "0").replace(" ", "").replace(",", ".")
        try:
            q = Decimal(raw)
            if not q.is_finite() or q < 0 or q >= Decimal("1e8"):
                raise ValueError
        except (ArithmeticError, ValueError):
            raise ValidationError(f"{f.name}: miqdor noto'g'ri")
        q = _q(q)
        if q > 0:
            rows.append((f, q))
    if po is None:
        from apps.core.numbering import lock_numbers

        lock_numbers("manual_task")
        po = ProductionOrder(created_by=user,
                             manual_number=(ProductionOrder.objects.aggregate(m=Max("manual_number"))["m"] or 0) + 1)
        kept = False
    else:
        if po.manual_number is None:
            raise ValidationError("Bu zayavka buyurtmadan yaratilgan — maydonlarni buyurtmada o'zgartiring")
        if po.client_order_id:
            raise ValidationError("Topshiriq buyurtmaga bog'langan — tahrirlab bo'lmaydi")
        if po.status != ProductionOrder.Status.NEW or po.jobs.exclude(status=ProductionJob.Status.CANCELLED).exists():
            raise ValidationError("Ish boshlangan — tahrirlab bo'lmaydi")
        po.items.filter(field_key__in=known).delete()
        kept = po.items.exists()  # keyin o'chirilgan maydon qatori saqlanadi
    if not rows and not kept:
        raise ValidationError("Kamida bitta maydonga (ПВХ, ТЕРМО ...) kv kiriting")
    for k, v in attrs.items():
        setattr(po, k, v)
    po.save()
    for f, q in rows:
        ProductionOrderItem.objects.create(production_order=po, qty=q, name=f.name, field_key=f.key)
    return po


def linkable_orders(po, orders):
    """Qo'lda topshiriqni bog'lash mumkin bo'lgan buyurtmalar (orders — foydalanuvchi ko'ra oladiganlari)."""
    qs = orders.exclude(status__in=["delivered", "cancelled"])
    qs = qs.exclude(pk__in=ProductionOrder.objects.filter(client_order__isnull=False)
                    .exclude(status=ProductionOrder.Status.CANCELLED).values("client_order_id"))
    qs = qs.exclude(pk__in=ProductionJob.objects.filter(order__isnull=False)
                    .exclude(status=ProductionJob.Status.CANCELLED).values("order_id"))
    qs = qs.exclude(sales__status__in=["draft", "completed"])
    return qs.filter(client_id=po.client_id) if po.client_id else qs


@transaction.atomic
def link_manual_order(po, order):
    """T-… topshiriqni buyurtmaga bog'lash: topshiriq, bosqichlar, fayllar, ish haqi va material buyurtmaga o'tadi."""
    from apps.orders.models import Order, OrderFile
    from apps.orders.services import order_production_fields

    po = ProductionOrder.objects.select_for_update().get(pk=po.pk)
    if po.manual_number is None:
        raise ValidationError("Faqat qo'lda ochilgan (T-…) topshiriq bog'lanadi")
    if po.client_order_id:
        raise ValidationError("Topshiriq allaqachon buyurtmaga bog'langan")
    if po.status == ProductionOrder.Status.CANCELLED:
        raise ValidationError("Bekor qilingan topshiriqni bog'lab bo'lmaydi")
    order = Order.objects.select_for_update().get(pk=order.pk)
    if not linkable_orders(po, Order.objects.filter(pk=order.pk)).exists():
        raise ValidationError("Bu buyurtmaga bog'lab bo'lmaydi: u ishlab chiqarishga berilgan, sotilgan, yopilgan "
                              "yoki mijozi boshqa")

    fields = {f.key: (f, q) for f, q in (order_production_fields(order, all_fields=True) or [])}
    items = {it.field_key: it for it in po.items.all() if it.field_key in fields}
    in_order = {k: q for k, (_, q) in fields.items() if q > 0}
    if not in_order:  # buyurtmada kv yo'q — topshiriqdan to'ldiriladi
        order.extra = {**(order.extra or {}), **{k: f"{Decimal(it.qty).normalize():f}" for k, it in items.items()}}
        order.volume = sum((Decimal(it.qty) for k, it in items.items() if fields[k][0].in_total), ZERO)
        order.save(update_fields=["extra", "volume", "updated_at"])
    else:
        for k, it in items.items():
            have = in_order.get(k, ZERO)
            if have < it.qty:
                raise ValidationError(f"{it.name}: topshiriqda {Decimal(it.qty).normalize():f} m², buyurtmada "
                                      f"{have.normalize():f} m² — avval buyurtmadagi kv'ni to'g'rilang")
        for k, q in in_order.items():  # buyurtmada ko'p bo'lsa — qolgani keyin beriladi
            if k in items:
                if items[k].qty != q:
                    items[k].qty = q
                    items[k].save(update_fields=["qty"])
            else:
                ProductionOrderItem.objects.create(production_order=po, qty=q, name=fields[k][0].name, field_key=k)

    po.client_order, po.linked_at = order, timezone.now()
    po.save(update_fields=["client_order", "linked_at", "updated_at"])
    po.jobs.update(order=order)
    ProductionTask.objects.filter(job__production_order=po).update(order=order)
    OrderFile.objects.filter(production_order=po).update(order=order)

    active = ProductionJob.objects.filter(production_order=po).exclude(status=ProductionJob.Status.CANCELLED).first()
    if active is None:
        _order_event(order, "sent_to_production")
        return po
    refresh_job_status(active)
    if order.status in (order.Status.NEW, order.Status.CONFIRMED) and not apply_order_event(order, "production_started"):
        order.status = order.Status.IN_PRODUCTION
        order.save()
    po.refresh_from_db()
    if po.status == ProductionOrder.Status.DONE or order.tasks.exclude(status=ProductionTask.Status.DONE).exists():
        order.on_task_changed()  # hammasi tugagan, lekin qolgan kv berilmagan bo'lsa — "Tayyor" qilinmaydi
    return po


def unlink_manual_order(po):
    """Buyurtma o'chirilganda T-… topshiriq va uning fayllari saqlanadi."""
    po.files.update(order=None)
    ProductionTask.objects.filter(job__production_order=po).update(order=None)
    po.jobs.update(order=None)
    po.client_order = po.linked_at = None
    po.save(update_fields=["client_order", "linked_at", "updated_at"])


def production_order_cost(po):
    """Topshiriq xarajati: material (berilgan − qaytarilgan) + ishbay haq, asosiy valyutada."""
    from apps.core.currency import company_base_currency
    from apps.core.models import SystemSettings
    from apps.core.money import RateNotFound
    from apps.hr.models import PieceworkEntry
    from apps.warehouse.models import StockMove
    from apps.warehouse.services import sale_unit_price

    base, warnings = company_base_currency(), set()

    def cv(amount, cur, day):
        try:
            return convert(amount, cur, base, day)
        except RateNotFound as e:
            warnings.add(str(e))
            return ZERO

    mats, labor, materials = {}, {}, {}
    moves = StockMove.objects.filter(job__production_order=po, sale__isnull=True).filter(
        Q(type=StockMove.Type.OUT) | Q(type=StockMove.Type.IN, is_return=True)).select_related("material")
    for mv in moves:
        sign = 1 if mv.type == StockMove.Type.OUT else -1
        r = mats.setdefault(mv.material_id, {"name": mv.material.name, "unit": mv.material.get_unit_display(), "qty": ZERO, "amount": ZERO})
        materials[mv.material_id] = mv.material
        r["qty"] += sign * mv.qty
        r["amount"] += sign * cv(mv.qty * mv.price, mv.currency, mv.date)
    for p in PieceworkEntry.objects.filter(task__job__production_order=po).select_related("employee", "task__operation"):
        r = labor.setdefault((p.employee_id, p.task.operation_id), {"employee": p.employee.full_name, "operation": p.task.operation.name,
                                                                    "unit": p.task.operation.get_unit_display(), "qty": ZERO, "amount": ZERO})
        r["qty"] += p.qty
        r["amount"] += cv(p.amount, "UZS", p.date)
    cent = Decimal("0.01")
    real_sum = sum((r["amount"] for r in mats.values()), ZERO).quantize(cent)
    source = SystemSettings.load().production_price_source
    if source == "sale":
        for mid, r in mats.items():
            unit = sale_unit_price(materials[mid], po.client, base, po.date)
            if unit and r["qty"] > 0:
                r["amount"] = r["qty"] * unit
    m_rows = [r for r in mats.values() if r["qty"] or r["amount"]]
    m_sum = sum((r["amount"] for r in m_rows), ZERO).quantize(cent)
    l_sum = sum((r["amount"] for r in labor.values()), ZERO).quantize(cent)
    out = lambda rows: [{**r, "qty": str(_q(r["qty"])), "amount": str(r["amount"].quantize(cent))} for r in rows]  # noqa: E731
    return {"currency": base, "materials": out(m_rows), "labor": out(labor.values()), "materials_total": str(m_sum),
            "price_source": source, "materials_cost": str(real_sum),
            "labor_total": str(l_sum), "total": str(m_sum + l_sum), "warnings": sorted(warnings)}


def production_order_from_client_order(order, user=None):
    """Mijoz buyurtmasidan ishlab chiqarish buyurtmasi (zayavka): faqat kv maydonlari (ПВХ, ТЕРМО ...).
    Pozitsiyalar (tovarlar) ishlab chiqarilmaydi — ombordan sotiladi. Texjarayon ish boshlanganda tanlanadi."""
    existing = order.production_orders.exclude(status=ProductionOrder.Status.CANCELLED).first()
    if existing:
        return existing, False
    if order.jobs.exclude(status=ProductionJob.Status.CANCELLED).exists():
        raise ValidationError(f"Buyurtma allaqachon ishlab chiqarishga berilgan ({order_already_in_production(order)})")
    volumes = list(order.volumes.select_related("process"))
    from apps.orders.services import order_production_fields

    kv_fields = order_production_fields(order) or []
    if not volumes and not kv_fields:
        raise ValidationError("Buyurtmaning ishlab chiqarish maydonlarida (ПВХ, ТЕРМО ...) qiymat yo'q")
    po = ProductionOrder.objects.create(client_order=order, plan_date=order.production_date or order.plan_date,
                                        branch_id=order.branch_id, created_by=user, note=f"Buyurtma №{order.number} asosida")
    for f, q in kv_fields:  # kv maydonlari: "ПВХ = 30 m²" — texjarayon ish boshlanganda tanlanadi
        ProductionOrderItem.objects.create(production_order=po, qty=q, name=f.name, field_key=f.key)
    for v in volumes:  # hajm qatorlari: "Termo — 45 kv"
        ProductionOrderItem.objects.create(production_order=po, process=v.process, qty=v.qty,
                                           name=v.process.name + (f" ({v.note})" if v.note else ""))
    _order_event(order, "sent_to_production")
    return po, True


def material_unit_cost(material):
    """Materialning joriy o'rtacha tannarxi (omborlardagi qoldiq bo'yicha, bo'lmasa xarid narxi)."""
    stocks = [st for st in material.stocks.all() if st.qty > 0]
    q = sum((st.qty for st in stocks), ZERO)
    return (sum((st.qty * st.avg_cost for st in stocks), ZERO) / q) if q else material.purchase_price


def order_material_plan(order):
    """Mijoz buyurtmasi uchun material ehtiyoji (MoySklad: Заказ → Материалы).

    Pozitsiyalardagi mahsulotlar texkartasi bo'yicha: me'yor / chiqish miqdori × buyurtma miqdori,
    ustiga faol smetaning A bloki (chiqindi bilan). Berilgani (ombordan chiqim), rezerv va bo'sh qoldiq bilan.
    """
    from django.db.models import Q, Sum

    from apps.warehouse.models import Material, Reservation, Stock, StockMove

    products, need = [], {}

    def add(mat, qty, source):
        r = need.setdefault(mat.id, {"material": mat, "need": ZERO, "sources": []})
        r["need"] += qty
        r["sources"].append(source)

    for it in order.items.select_related("product"):
        if not it.product_id:
            continue
        tc = order_techcard(order, it.product_id)
        products.append({"item": it.id, "product": it.product_id, "name": it.product.name, "code": it.product.code,
                         "qty": str(_q(Decimal(it.qty))), "unit": it.product.get_unit_display(),
                         "techcard": tc.id if tc else None, "techcard_name": tc.name if tc else None})
        if not tc:
            continue
        out = tc.output_qty or Decimal("1")
        for m in tc.materials.select_related("material"):
            if not m.material.is_stocked:
                continue
            norm = Decimal(m.qty) / out
            add(m.material, _q(norm * Decimal(it.qty)),
                {"kind": "techcard", "label": it.product.name, "qty": str(_q(Decimal(it.qty))), "norm": str(_q(norm)),
                 "need": str(_q(norm * Decimal(it.qty))), "techcard": tc.id})

    est = order.active_estimate
    if est:
        for row in est.materials.select_related("material"):
            q = _q(row.qty_with_waste)
            add(row.material, q, {"kind": "estimate", "label": f"Smeta v{est.version}" if hasattr(est, "version") else "Smeta",
                                  "qty": None, "norm": None, "need": str(q)})

    issued = {mid: r["qty"] for mid, r in net_issued(order_material_moves(order)).items()}
    for mid in issued:
        if mid not in need:  # rejada yo'q — ishlab chiqarishda qo'shimcha sarflangan
            add(Material.objects.get(pk=mid), ZERO, {"kind": "extra", "label": "Ishlab chiqarishda qo'shimcha", "qty": None,
                                                     "norm": None, "need": "0"})
    reserved = {r["material_id"]: r["s"] for r in Reservation.objects.filter(order=order, material_id__in=list(need))
                .values("material_id").annotate(s=Sum("qty"))}
    free, total, band = {}, {}, {}
    for st in Stock.objects.filter(material_id__in=list(need)):
        free[st.material_id] = free.get(st.material_id, ZERO) + (st.qty - st.reserved)
        total[st.material_id] = total.get(st.material_id, ZERO) + st.qty
        band[st.material_id] = band.get(st.material_id, ZERO) + st.reserved

    rows = []
    for mid, r in need.items():
        mat = r["material"]
        iss = issued.get(mid) or ZERO
        res = reserved.get(mid) or ZERO
        left = max(ZERO, r["need"] - iss)
        avail = free.get(mid, ZERO)
        short = max(ZERO, left - res - max(avail, ZERO))
        rows.append({"material": mid, "name": mat.name, "code": mat.code, "unit": mat.get_unit_display(),
                     "need": str(_q(r["need"])), "issued": str(_q(iss)), "left": str(_q(left)),
                     "reserved": str(_q(res)), "available": str(_q(avail)), "shortage": str(_q(short)),
                     "stock": str(_q(total.get(mid, ZERO))), "stock_reserved": str(_q(band.get(mid, ZERO))),
                     "sources": r["sources"]})
    # qo'shimcha: ishlab chiqarishda "qo'shimcha" kiritilgani va buyurtmadan qo'lda berilgani (qaytarilgani ayirilib)
    extra = {}
    for mv in order_material_moves(order):
        if is_extra_move(mv):
            extra[mv.material_id] = extra.get(mv.material_id, ZERO) + (mv.qty if mv.type == StockMove.Type.OUT else -mv.qty)
    for mid, q in prelink_cover(order).items():
        extra[mid] = extra.get(mid, ZERO) - q
    ediff = estimate_material_diff(order)
    for r in rows:
        r["extra"] = str(_q(max(ZERO, min(extra.get(r["material"], ZERO), Decimal(r["issued"])))))
        t, g = ediff.get(r["material"], (None, None))
        r["est_target"] = str(_q(t)) if t is not None else None
        r["est_diff"] = str(_q(t - g)) if t is not None else "0"
    # buyurtmaning umumiy materiallari: rejada (smeta / texkarta) borlari + berilganlari (qo'shimchalar ham);
    # smetadan olib tashlangan va berilmagani ko'rinmaydi
    rows = [r for r in rows if Decimal(r["need"]) > 0 or Decimal(r["issued"]) != 0 or Decimal(r["est_diff"]) != 0]
    rows.sort(key=lambda x: x["name"])
    return {"products": products, "rows": rows, "est_progress": str(_q((estimate_progress(order) or ZERO) * 100)),
            "est_out_of_sync": any(Decimal(r["est_diff"]) != 0 for r in rows)}
