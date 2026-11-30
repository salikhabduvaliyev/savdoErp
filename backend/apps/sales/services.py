from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.core.models import Branch, SystemSettings
from apps.core.money import convert
from apps.core.tenancy import current_branch_id

from .models import Sale, SaleItem

ZERO = Decimal("0")


def _branch_id():
    return current_branch_id() or Branch.objects.filter(is_main=True).values_list("id", flat=True).first()


def order_production_pending(order):
    """Buyurtma ishlab chiqarishga berilgan va hali tugallanmagan bo'lsa — tugallanmagan hujjatlar ro'yxati."""
    from apps.production.models import ProductionJob, ProductionOrder

    pending = [f"ishlab chiqarish buyurtmasi №{po.number}" for po in
               order.production_orders.exclude(status__in=[ProductionOrder.Status.CANCELLED, ProductionOrder.Status.DONE])]
    pending += [f"topshiriq №{j.number}" for j in
                order.jobs.exclude(status__in=[ProductionJob.Status.CANCELLED, ProductionJob.Status.DONE])]
    return pending


def _check_contract(order):
    """Qarz shartnoma summasidan yuritiladi — summasiz buyurtma pozitsiya narxida sotilib ketmasin."""
    from apps.orders.services import has_contract_field

    if order.amount <= 0 and has_contract_field():
        raise ValidationError("Buyurtmada shartnoma summasi kiritilmagan — avval uni kiriting")


def rebalance_drafts(order, diff):
    """Buyurtma summasi o'zgardi: shu buyurtmaning qoralama sotuvi (o'tkazish belgisi olingan) ham shuncha o'zgaradi —
    "Ishlab chiqarish xizmati" qatori orqali, yetmasa yoki yaxlitlash qoldig'i bo'lsa chegirma orqali."""
    from decimal import ROUND_UP

    from apps.warehouse.services import production_service

    svc = production_service()
    for sale in order.sales.filter(status=Sale.Status.DRAFT):
        target = max(ZERO, sale.total + diff)
        items = list(sale.items.order_by("position", "id"))
        line = next((i for i in items if i.product_id == svc.id), None)
        need = target - sum((i.amount for i in items if i is not line), ZERO)
        if need > 0:
            if line is None:
                line = SaleItem(sale=sale, order=order, product=svc, name=svc.name, unit=svc.get_unit_display(),
                                qty=1, position=len(items))
            line.discount_pct = ZERO
            line.price = (need / line.qty).quantize(Decimal("0.01"), rounding=ROUND_UP)
            line.save()
            sale.discount = line.amount - need
        else:
            if line is not None and len(items) > 1:
                line.delete()
            elif line is not None:
                line.price = ZERO
                line.save()
            sale.discount = -need
        sale.save(update_fields=["discount", "updated_at"])


@transaction.atomic
def sale_from_order(order, user):
    """Tayyor buyurtmadan sotuv qoralamasi (yoki mavjud qoralamani qaytaradi)."""
    from apps.orders.models import Order

    existing = order.sales.exclude(status=Sale.Status.CANCELLED).first()
    if existing:
        return existing, False
    if order.status == Order.Status.CANCELLED:
        raise ValidationError("Bekor qilingan buyurtmani sotib bo'lmaydi")
    _check_contract(order)
    pending = order_production_pending(order)
    if pending:
        raise ValidationError(f"Ishlab chiqarish tugallanmagan ({', '.join(pending)}) — avval ishlab chiqarishni yakunlang")
    sale = Sale.objects.create(
        client=order.client, currency=order.currency, order=order, branch_id=order.branch_id or _branch_id(),
        seller=user, created_by=user, note=f"Buyurtma №{order.number} asosida",
        price_type=order.client.price_type,
    )
    items = list(order.items.select_related("product"))
    if items:
        # MoySklad: buyurtma pozitsiyalari jo'natishga ko'chadi; tovarlar ombordan chiqim qilinadi
        for pos, it in enumerate(items):
            SaleItem.objects.create(sale=sale, order=order, product=it.product, name=it.name, unit=it.unit,
                                    qty=it.qty, price=it.price, discount_pct=it.discount_pct, position=pos)
        # sotuv jami — buyurtma (shartnoma) summasi: farqi xizmat qatori yoki chegirma
        diff = order.amount - sum((i.amount for i in items), ZERO)
        if diff > 0:
            from apps.warehouse.services import production_service

            svc = production_service()
            SaleItem.objects.create(sale=sale, order=order, product=svc, name=svc.name, unit=svc.get_unit_display(),
                                    qty=1, price=diff, position=len(items))
        elif diff < 0 < order.amount:
            sale.discount = -diff
            sale.save(update_fields=["discount"])
        if not sale.warehouse_id:
            from apps.warehouse.services import default_warehouse

            sale.warehouse = default_warehouse()
            sale.save(update_fields=["warehouse"])
    else:
        SaleItem.objects.create(sale=sale, order=order, name=f"Buyurtma №{order.number}", unit="buyurtma",
                                qty=1, price=order.amount, position=0)
    return sale, True


@transaction.atomic
def sale_from_order_form(order, user, data, complete=True):
    """Buyurtmadan sotuv — formada (buyurtma qiymatlari bilan oldindan to'ldirilgan, o'zgartirilgan) saqlanganda.
    Qoralama yaratilmaydi: sotuv darhol o'tkaziladi (complete=True)."""
    from apps.orders.models import Order

    existing = order.sales.exclude(status=Sale.Status.CANCELLED).first()
    if existing:
        raise ValidationError(f"Bu buyurtma bo'yicha sotuv №{existing.number} allaqachon bor")
    if order.status == Order.Status.CANCELLED:
        raise ValidationError("Bekor qilingan buyurtmani sotib bo'lmaydi")
    _check_contract(order)
    pending = order_production_pending(order)
    if pending:
        raise ValidationError(f"Ishlab chiqarish tugallanmagan ({', '.join(pending)}) — avval ishlab chiqarishni yakunlang")
    items = data.pop("items", [])
    if not items:
        raise ValidationError("Sotuvda qatorlar yo'q")
    data.pop("client", None)
    data.pop("currency", None)
    sale = Sale.objects.create(client=order.client, currency=order.currency, order=order,
                               branch_id=order.branch_id or _branch_id(), seller=user, created_by=user, **data)
    for pos, it in enumerate(items):
        SaleItem.objects.create(sale=sale, order=order, position=pos, **it)
    if complete:
        complete_sale(sale)
    return sale


def _order_issued(order_id, product_id, currency):
    """Buyurtmaga ishlab chiqarishda berilgan tovar (qaytarilgani ayirilib): (miqdor, tannarx)."""
    from django.db.models import Q

    from apps.warehouse.models import StockMove

    moves = StockMove.objects.filter(material_id=product_id, sale__isnull=True).filter(
        Q(type=StockMove.Type.OUT) | Q(type=StockMove.Type.IN, is_return=True)).filter(
        Q(order_id=order_id) | Q(job__order_id=order_id) | Q(job__production_order__client_order_id=order_id))
    qty = cost = ZERO
    for m in moves:
        sign = 1 if m.type == StockMove.Type.OUT else -1
        qty += sign * m.qty
        cost += sign * convert(m.qty * m.price, m.currency, currency, m.date)
    return max(ZERO, qty), max(ZERO, cost)


def recost_stock_lines(moves):
    """Chiqim narxlari qayta baholandi — shu tovarlar sotilgan qatorlarning saqlangan tannarxi ham yangilanadi."""
    from apps.warehouse.models import StockMove

    targets = set()
    for mv in moves:
        if mv.sale_id:
            targets.add((mv.sale_id, mv.material_id))
            continue
        job = mv.job
        order_id = mv.order_id or (job.order_id if job else None) or (
            job.production_order.client_order_id if job and job.production_order_id else None)
        if order_id:
            targets |= {(pk, mv.material_id) for pk in Sale.objects.filter(order_id=order_id).values_list("pk", flat=True)}
    for sale_id, product_id in targets:
        sale = Sale.objects.filter(pk=sale_id, status=Sale.Status.COMPLETED).first()
        items = list(sale.items.filter(product_id=product_id, no_stock=False).order_by("position", "id")) if sale else []
        total_qty = sum((i.qty for i in items), ZERO)
        if not total_qty:
            continue
        own_qty = total = ZERO
        for m in StockMove.objects.filter(sale=sale, material_id=product_id, type=StockMove.Type.OUT):
            own_qty += m.qty
            total += convert(m.qty * m.price, m.currency, sale.currency, m.date)
        from_order = max(ZERO, total_qty - own_qty)
        if from_order and sale.order_id:
            done_qty, done_cost = _order_issued(sale.order_id, product_id, sale.currency)
            if done_qty:
                total += done_cost * min(from_order, done_qty) / done_qty
        total, given = total.quantize(Decimal("0.01")), ZERO
        for n, i in enumerate(items):
            part = total - given if n == len(items) - 1 else (total * i.qty / total_qty).quantize(Decimal("0.01"))
            given += part
            SaleItem.objects.filter(pk=i.pk).update(cost_amount=part)


@transaction.atomic
def complete_sale(sale):
    from apps.orders.models import Order
    from apps.warehouse.models import StockMove
    from apps.warehouse.services import post_move

    sale = Sale.objects.select_for_update().get(pk=sale.pk)
    if sale.status != Sale.Status.DRAFT:
        raise ValidationError("Faqat qoralama sotuvni yakunlash mumkin")
    if sale.order_id:
        _check_contract(sale.order)
        from apps.warehouse.services import release_order

        release_order(sale.order)  # buyurtma rezervi — sotuvning o'zi uchun bo'shatiladi
    items = list(sale.items.select_related("product", "order"))
    if not items:
        raise ValidationError("Sotuvda qatorlar yo'q")
    if sale.total < 0:
        raise ValidationError("Chegirma summadan katta bo'lishi mumkin emas")
    allow_negative = SystemSettings.load().allow_negative_stock
    covered = {}  # ishlab chiqarishda chiqarilgani — bir tovar ikki qatorda bo'lsa ikki marta hisoblanmasin
    for it in items:
        if it.no_stock:
            # ishlab chiqarishda allaqachon chiqarilgan material: tannarx = narx (foyda xizmat qatorida)
            it.cost_amount = (Decimal(it.qty) * Decimal(it.price)).quantize(Decimal("0.01"))
            it.save(update_fields=["cost_amount"])
            continue
        if it.product_id and it.product.is_stocked and it.order_id:
            # buyurtma materiali: ishlab chiqarishda chiqarilgani hisobga olinadi, faqat qolgani ombordan
            done_qty, done_cost = _order_issued(it.order_id, it.product_id, sale.currency)
            key = (it.product_id, it.order_id)
            used_qty = min(done_qty - covered.get(key, ZERO), Decimal(it.qty))
            covered[key] = covered.get(key, ZERO) + used_qty
            cost = done_cost * (used_qty / done_qty) if done_qty else Decimal("0")
            rest = Decimal(it.qty) - used_qty
            if rest > 0:
                if not sale.warehouse_id:
                    raise ValidationError("Tovar sotish uchun omborni tanlang")
                move = post_move(StockMove(date=sale.date, type=StockMove.Type.OUT, material=it.product, warehouse=sale.warehouse,
                                           qty=rest, sale=sale, created_by=sale.created_by, note=f"Sotuv №{sale.number}"),
                                 allow_negative=allow_negative)
                cost += convert(move.amount, move.currency, sale.currency, sale.date)
            it.cost_amount = cost.quantize(Decimal("0.01"))
            it.save(update_fields=["cost_amount"])
            continue
        if it.product_id and it.product.is_stocked:
            if not sale.warehouse_id:
                raise ValidationError("Tovar sotish uchun omborni tanlang")
            move = post_move(StockMove(
                date=sale.date, type=StockMove.Type.OUT, material=it.product, warehouse=sale.warehouse,
                qty=it.qty, sale=sale, created_by=sale.created_by, note=f"Sotuv №{sale.number}",
            ), allow_negative=allow_negative)
            it.cost_amount = convert(move.amount, move.currency, sale.currency, sale.date).quantize(Decimal("0.01"))
            it.save(update_fields=["cost_amount"])
        else:
            # buyurtmali sotuvda xizmat tannarxi jonli hisoblanadi (sale_line_costs): keyin yozilgan haq va xarajat ham kiradi;
            # buyurtmasiz xizmat — kirim narxi bo'yicha
            it.cost_amount, it.cost_price = ZERO, None
            unit = service_unit_cost(it, sale)
            if unit > 0:
                it.cost_price = unit.quantize(Decimal("0.0001"))  # narx keyin o'zgarsa, bu sotuv foydasi o'zgarmaydi
                if not sale.order_id:
                    it.cost_amount = (it.qty * it.cost_price).quantize(Decimal("0.01"))
            it.save(update_fields=["cost_amount", "cost_price"])
    sale.status = Sale.Status.COMPLETED
    sale.completed_at = timezone.now()
    sale.save(update_fields=["status", "completed_at", "updated_at"])
    if sale.order_id:
        from apps.hr.services import accrue_order_tariffs

        accrue_order_tariffs(sale.order, sale)  # montaj komandasi va h.k. — tarif × kv
        from apps.orders.models import apply_order_event

        # "Sotuv o'tkazilganda" statusiga bog'langan bo'lsa — o'sha, bo'lmasa "Topshirildi" turi
        if not apply_order_event(sale.order, "sold") and sale.order.status != Order.Status.DELIVERED:
            sale.order.status = Order.Status.DELIVERED
            sale.order.save()
    return sale


@transaction.atomic
def cancel_sale(sale):
    from apps.orders.models import Order
    from apps.warehouse.models import StockMove
    from apps.warehouse.services import post_move

    sale = Sale.objects.select_for_update().get(pk=sale.pk)
    if sale.status == Sale.Status.CANCELLED:
        raise ValidationError("Sotuv allaqachon bekor qilingan")
    if sale.transactions.exists():
        raise ValidationError("Sotuvga to'lov qabul qilingan — avval to'lovni qaytaring (Moliya)")
    if sale.status == Sale.Status.COMPLETED:
        # ombordan chiqqan tovarlarni qaytarish (o'sha tannarx bilan)
        for mv in StockMove.objects.filter(sale=sale, type=StockMove.Type.OUT):
            post_move(StockMove(date=timezone.localdate(), type=StockMove.Type.IN, material=mv.material,
                                warehouse=mv.warehouse, qty=mv.qty, price=mv.price, sale=sale,
                                note=f"Sotuv №{sale.number} bekor qilindi"))
        if sale.order_id and sale.order.status == Order.Status.DELIVERED:
            sale.order.status = Order.Status.READY
            sale.order.delivered_at = None
            sale.order.save()
    sale.status = Sale.Status.CANCELLED
    sale.save(update_fields=["status", "updated_at"])
    sale.tariff_entries.all().delete()
    return sale


def register_payment(sale, *, account, amount, date=None, description="", user=None):
    from apps.finance.models import Transaction

    if sale.status == Sale.Status.CANCELLED:
        raise ValidationError("Bekor qilingan sotuvga to'lov qabul qilinmaydi")
    amount = Decimal(str(amount))
    if amount <= 0:
        raise ValidationError("Summa musbat bo'lishi kerak")
    # Valyuta xatosidan himoya: sotuv valyutasidagi ekvivalent qoldiqdan sezilarli oshmasin
    remaining = sale.total - sale.paid
    in_sale_cur = convert(amount, account.currency, sale.currency, date or timezone.localdate())
    if in_sale_cur > remaining * Decimal("1.01") + Decimal("1"):
        raise ValidationError(
            f"To'lov qoldiqdan katta: {in_sale_cur:,.2f} {sale.currency} > qoldiq {remaining:,.2f} {sale.currency}. "
            f"Hisob valyutasini tekshiring ({account.currency})."
        )
    t = Transaction(date=date or timezone.localdate(), account=account, kind=Transaction.Kind.CLIENT_PAYMENT,
                    amount=amount, sale=sale, client=sale.client, order=sale.order,
                    description=description or f"Sotuv №{sale.number} — to'lov", created_by=user)
    t.full_clean(exclude=["company", "direction", "currency"])
    t.save()
    return t


def service_unit_cost(item, sale=None):
    """Sotuvdagi xizmat qatorining 1 birlik kirim narxi (sotuv valyutasida); narx yo'q bo'lsa 0."""
    if not item.product_id or item.product.is_stocked:
        return ZERO
    if item.cost_price is not None:
        return item.cost_price
    if not item.product.purchase_price:
        return ZERO
    sale = sale or item.sale
    return Decimal(convert(item.product.purchase_price, item.product.currency, sale.currency, sale.date))


def freeze_service_cost(product, price, currency):
    """Xizmat kirim narxi o'zgaryapti: narxi hali saqlanmagan sotilgan qatorlar eski narxda qoladi."""
    for i in SaleItem.objects.filter(product=product, sale__status=Sale.Status.COMPLETED, cost_price__isnull=True) \
            .select_related("sale"):
        unit = Decimal(convert(price, currency, i.sale.currency, i.sale.date)).quantize(Decimal("0.0001"))
        SaleItem.objects.filter(pk=i.pk).update(cost_price=unit)


def sale_costs(sale):
    """Yakunlangan sotuv: ({item_id: tannarx}, buyurtma xarajatlari) — sotuv valyutasida. Foydaning yagona manbasi.

    Ombordagi tovar/material — haqiqiy chiqim tannarxi. Buyurtmali sotuvda qatorlar jami = buyurtma tannarxi (order_costing)
    buyurtma xarajatlarisiz (transport va h.k.): savdo foydasida ular ko'rsatilmaydi, "Buyurtmalar foydasi"da alohida.
    "Ishlab chiqarish xizmati" qatoriga ish jarayonlari, qo'shimcha xizmatlar va montaj, boshqa xizmatga — o'z kirim narxi."""
    items = list(sale.items.all())
    costs = {i.id: i.cost_amount for i in items}
    if sale.status != Sale.Status.COMPLETED or not sale.order_id or not items:
        return costs, ZERO
    others = list(Sale.objects.filter(order_id=sale.order_id, status=Sale.Status.COMPLETED).exclude(pk=sale.pk)
                  .prefetch_related("items"))
    if any(o.pk < sale.pk for o in others):
        return costs, ZERO  # buyurtma tannarxi va xarajati birinchi sotuvda
    from apps.orders.services import order_costing

    costing = order_costing(sale.order)
    expenses = Decimal(costing["summary"]["expenses"])
    target = Decimal(costing["cost"]) - expenses - sum((i.cost_amount for o in others for i in o.items.all()), ZERO)
    services = [i for i in items if not i.no_stock and not (i.product_id and i.product.is_stocked)]
    made = [i for i in services if i.product_id and i.product.system_code == "production_service"]
    priced = [i for i in services if i not in made and service_unit_cost(i, sale) > 0]
    for i in services:
        costs[i.id] = (i.qty * service_unit_cost(i, sale)).quantize(Decimal("0.01")) if i in priced else ZERO
    rest = target - sum(costs.values(), ZERO)
    lines = made or [i for i in services if i not in priced] or services or items
    weight = sum((i.amount for i in lines), ZERO)
    given = ZERO
    for n, i in enumerate(lines):
        last = n == len(lines) - 1
        part = rest - given if last else (rest * (i.amount / weight if weight else Decimal(1) / len(lines))).quantize(Decimal("0.01"))
        costs[i.id] += part
        given += part
    return costs, expenses


def sale_line_costs(sale):
    return sale_costs(sale)[0]


def sales_facts(date_from, date_to):
    """Davrdagi yakunlangan sotuvlar: (sotuv, tushum, {item_id: tannarx}, buyurtma xarajatlari) — sotilgan kunda."""
    from django.db.models import prefetch_related_objects

    from apps.orders.services import COSTING_PREFETCH

    sales = list(Sale.objects.filter(status=Sale.Status.COMPLETED, date__range=(date_from, date_to))
                 .select_related("order__client", "client", "seller").prefetch_related("items__product"))
    prefetch_related_objects([s.order for s in sales if s.order_id], *COSTING_PREFETCH)
    for sale in sales:
        total = sum((i.amount for i in sale.items.all()), ZERO) - (sale.discount or ZERO)
        yield (sale, total, *sale_costs(sale))


def return_facts(date_from, date_to):
    """Mijoz qaytarishlari (tushum va tannarxni kamaytiradi): (hujjat, summa, tannarx)."""
    from apps.warehouse.documents import doc_cost
    from apps.warehouse.models import StockDoc

    for d in StockDoc.objects.filter(type="sales_return", posted=True, date__range=(date_from, date_to)) \
            .prefetch_related("items", "moves"):
        yield d, d.total, doc_cost(d)


def sales_revenue_cost(date_from, date_to):
    """Davrdagi (tushum, tannarx, sotilgan buyurtmalar xarajati) MoneyBag'lari: sotuvlar − mijoz qaytarishlari."""
    from apps.core.money import MoneyBag

    revenue, cost, expenses = MoneyBag(), MoneyBag(), MoneyBag()
    for sale, total, costs, extra in sales_facts(date_from, date_to):
        revenue.add(total, sale.currency)
        cost.add(sum(costs.values(), ZERO), sale.currency)
        expenses.add(extra, sale.currency)
    for d, total, c in return_facts(date_from, date_to):
        revenue.add(-total, d.currency)
        cost.add(-c, d.currency)
    return revenue, cost, expenses


@transaction.atomic
def unpost_sale(sale):
    """O'tkazishni bekor qilish (MoySklad: "Проведено" belgisini olish): ombor harakatlari qaytariladi,
    sotuv qoralamaga aylanadi. To'lovlar saqlanadi."""
    from apps.orders.models import Order
    from apps.warehouse.documents import _reverse
    from apps.warehouse.models import StockMove

    sale = Sale.objects.select_for_update().get(pk=sale.pk)
    if sale.status != Sale.Status.COMPLETED:
        return sale
    if sale.returns.filter(posted=True).exists():
        raise ValidationError("Sotuv bo'yicha mijoz qaytarishi bor — avval qaytarishni bekor qiling")
    allow = SystemSettings.load().allow_negative_stock
    for mv in StockMove.objects.filter(sale=sale).select_related("material", "warehouse").order_by("-id"):
        _reverse(mv, allow)
    sale.items.update(cost_amount=ZERO, cost_price=None)
    sale.tariff_entries.all().delete()
    sale.status = Sale.Status.DRAFT
    sale.completed_at = None
    sale.save(update_fields=["status", "completed_at", "updated_at"])
    if sale.order_id and sale.order.status == Order.Status.DELIVERED:
        sale.order.status = Order.Status.READY
        sale.order.delivered_at = None
        sale.order.save()
    return sale


@transaction.atomic
def delete_sale(sale):
    """O'chirish (MoySklad uslubi — bekor qilish o'rniga): o'tkazilgan bo'lsa avval qaytariladi,
    to'lovlar o'chirilmaydi — mijozning avansi bo'lib qoladi."""
    if sale.returns.exists():
        raise ValidationError("Sotuv bo'yicha mijoz qaytarishi bor — avval qaytarishni o'chiring")
    unpost_sale(sale)
    sale.transactions.update(sale=None)
    sale.delete()


def profitability(date_from, date_to, by="product", currency="UZS", warehouse=None):
    """Foydalilik (MoySklad "Прибыльность"): tovar / mijoz / sotuvchi bo'yicha sotuv va qaytarishlar,
    tannarx, foyda va rentabellik — bitta hisobot valyutasida (sana bo'yicha kurs)."""
    from collections import defaultdict

    from apps.core.money import RateNotFound
    from apps.warehouse.models import StockDoc

    warnings = set()

    def cv(amount, cur, day):
        try:
            return convert(Decimal(amount or 0), cur, currency, day)
        except RateNotFound as e:
            warnings.add(str(e))
            return ZERO

    rows = defaultdict(lambda: {"docs": set(), "qty": ZERO, "revenue": ZERO, "cost": ZERO,
                                "ret_docs": set(), "ret_qty": ZERO, "ret_amount": ZERO, "ret_cost": ZERO})
    meta = {}
    sales = Sale.objects.filter(status=Sale.Status.COMPLETED, date__range=(date_from, date_to)) \
        .select_related("client", "seller").prefetch_related("items__product")
    if warehouse:
        sales = sales.filter(warehouse_id=warehouse)
    for sale in sales:
        items = list(sale.items.all())
        costs = sale_line_costs(sale)
        gross = sum((i.amount for i in items), ZERO)
        k = (1 - (sale.discount or ZERO) / gross) if gross else Decimal("1")  # umumiy chegirma qatorlarga bo'linadi
        for it in items:
            if by == "product":
                key = ("p", it.product_id) if it.product_id else ("n", it.name)
                meta.setdefault(key, {"name": it.name if not it.product_id else it.product.name,
                                      "code": it.product.code if it.product_id else "", "unit": it.unit or (it.product.get_unit_display() if it.product_id else "")})
            elif by == "client":
                key = ("c", sale.client_id)
                meta.setdefault(key, {"name": sale.client.name, "code": "", "unit": ""})
            else:
                key = ("s", sale.seller_id)
                meta.setdefault(key, {"name": sale.seller.full_name if sale.seller_id else "—", "code": "", "unit": ""})
            r = rows[key]
            r["docs"].add(sale.id)
            r["qty"] += it.qty
            r["revenue"] += cv(it.amount * k, sale.currency, sale.date)
            r["cost"] += cv(costs[it.id], sale.currency, sale.date)
    rets = StockDoc.objects.filter(type="sales_return", posted=True, date__range=(date_from, date_to)) \
        .select_related("counterparty", "sale__seller").prefetch_related("items__material", "moves")
    if warehouse:
        rets = rets.filter(warehouse_id=warehouse)
    for d in rets:
        moves = {m.material_id: m for m in d.moves.all()}
        for it in d.items.all():
            if by == "product":
                key = ("p", it.material_id)
                meta.setdefault(key, {"name": it.material.name, "code": it.material.code, "unit": it.material.get_unit_display()})
            elif by == "client":
                key = ("c", d.counterparty_id)
                meta.setdefault(key, {"name": d.counterparty.name if d.counterparty_id else "—", "code": "", "unit": ""})
            else:
                seller = d.sale.seller if d.sale_id else None
                key = ("s", seller.id if seller else None)
                meta.setdefault(key, {"name": seller.full_name if seller else "—", "code": "", "unit": ""})
            r = rows[key]
            r["ret_docs"].add(d.id)
            r["ret_qty"] += it.qty
            r["ret_amount"] += cv(it.amount, d.currency, d.date)
            mv = moves.get(it.material_id)
            if mv is not None:
                r["ret_cost"] += cv(Decimal(it.qty) * Decimal(mv.price), mv.currency, d.date)

    q = lambda v: str(Decimal(v).quantize(Decimal("0.01")))  # noqa: E731
    out = []
    tot = {k: ZERO for k in ("revenue", "cost", "ret_amount", "ret_cost", "profit", "docs")}  # sotuv bo'lmasa ham 0
    for key, r in rows.items():
        revenue = r["revenue"] - r["ret_amount"]
        cost = r["cost"] - r["ret_cost"]
        profit = revenue - cost
        row = {**meta[key], "key": f"{key[0]}:{key[1]}", "docs": len(r["docs"]), "qty": str(r["qty"]),
               "price": q(r["revenue"] / r["qty"]) if r["qty"] else "0", "cost_unit": q(r["cost"] / r["qty"]) if r["qty"] else "0",
               "revenue": q(r["revenue"]), "cost": q(r["cost"]),
               "ret_docs": len(r["ret_docs"]), "ret_qty": str(r["ret_qty"]), "ret_amount": q(r["ret_amount"]), "ret_cost": q(r["ret_cost"]),
               "profit": q(profit), "margin_pct": str((profit / revenue * 100).quantize(Decimal("0.1"))) if revenue else None}
        out.append(row)
        for f in ("revenue", "cost", "ret_amount", "ret_cost"):
            tot[f] += r[f]
        tot["profit"] += profit
        tot["docs"] += len(r["docs"])
    out.sort(key=lambda x: -Decimal(x["profit"]))
    net_rev = tot["revenue"] - tot["ret_amount"]
    totals = {k: q(v) for k, v in tot.items() if k != "docs"}
    totals["docs"] = int(tot["docs"])
    totals["margin_pct"] = str((tot["profit"] / net_rev * 100).quantize(Decimal("0.1"))) if net_rev else None
    return {"currency": currency, "by": by, "rows": out, "totals": totals, "warnings": sorted(warnings)}
