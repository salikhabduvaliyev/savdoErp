"""Ombor biznes-logikasi: harakatlarni o'tkazish, o'rtacha narx, rezerv, yetishmovchilik."""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from .models import Material, Reservation, Stock, StockCover, StockMove, Warehouse

ZERO = Decimal("0")


def _stock(material, warehouse) -> Stock:
    stock, _ = Stock.objects.select_for_update().get_or_create(material=material, warehouse=warehouse)
    return stock


def _receive(stock, qty, price):
    """Qoldiqqa kirim: o'rtacha tortilgan narx. Qoldiq 0 yoki minus bo'lsa, qolgan tovarning narxi — shu kirim narxi
    (minus qism kirimdan qoplanadi va chiqimda baholanadi, o'rtachani buzmaydi)."""
    price = Decimal(price)
    if stock.qty <= 0:
        stock.avg_cost = price
    else:
        stock.avg_cost = (stock.qty * stock.avg_cost + qty * price) / (stock.qty + qty)
    stock.qty += qty
    stock.save()


def _cover_shortage(move, shortage):
    """Kirim minusni qopladi: eng avval minusga chiqqan miqdorlar shu kirim narxida qayta baholanadi."""
    open_moves, found = [], ZERO
    for mv in StockMove.objects.filter(type=StockMove.Type.OUT, material=move.material, warehouse=move.warehouse) \
            .prefetch_related("covers").order_by("-id").iterator(chunk_size=200):
        free = mv.qty - sum((c.qty for c in mv.covers.all()), ZERO)
        if free <= 0:
            continue
        take = min(free, shortage - found)
        open_moves.append((mv, take))
        found += take
        if found >= shortage:
            break
    left, changed = min(shortage, Decimal(move.qty)), []
    for mv, take in reversed(open_moves):
        q = min(take, left)
        if q <= 0:
            break
        StockCover.objects.create(out_move=mv, in_move=move, qty=q)
        changed.append(mv.pk)
        left -= q
    reprice_moves(changed)


def reprice_moves(move_ids):
    """Chiqim narxi = dastlabki narx va qoplagan kirimlar narxining o'rtachasi; shu tovar sotuvlari tannarxi ham yangilanadi."""
    moves = list(StockMove.objects.filter(pk__in=move_ids).select_related("job__production_order"))
    for mv in moves:
        base = mv.base_price if mv.base_price is not None else mv.price
        covers = list(mv.covers.select_related("in_move"))
        done = sum((c.qty for c in covers), ZERO)
        total = (mv.qty - done) * base + sum((c.qty * c.in_move.price for c in covers), ZERO)
        mv.price = (total / mv.qty).quantize(Decimal("0.0001"))
        mv.base_price = base if covers else None
        StockMove.objects.filter(pk=mv.pk).update(price=mv.price, base_price=mv.base_price)
    if moves:
        from apps.sales.services import recost_stock_lines

        recost_stock_lines(moves)


def _newer_receipt(move):
    """Shu tovarning keyinroq (sana, soat) kirimi bormi — eski hujjat qayta saqlansa, xarid narxi ortga qaytmasin."""
    later = Q(date__gt=move.date) | Q(date=move.date, time__gt=move.time) if move.time else Q(date__gt=move.date)
    return StockMove.objects.filter(later, type=StockMove.Type.IN, material=move.material, price__gt=0, is_return=False,
                                    sale__isnull=True).exclude(doc__type="sales_return").exists()


@transaction.atomic
def post_move(move: StockMove, allow_negative=False, keep_price=False) -> StockMove:
    """Harakatni saqlaydi va qoldiqlarni yangilaydi (atomar). keep_price — tovar kartasidagi xarid narxi o'zgarmaydi."""
    material = move.material
    move.currency = material.currency
    qty = Decimal(move.qty)
    stock = _stock(material, move.warehouse)

    if move.type == StockMove.Type.IN:
        if qty <= 0:
            raise ValidationError("Kirim miqdori musbat bo'lishi kerak")
        # xarid / kirim minusni qoplaydi; materialni qaytarish, sotuvni bekor qilish va tayyor mahsulot — qoplamaydi
        buys = not (move.is_return or move.sale_id or move.job_id) and not (move.doc_id and move.doc.type == "sales_return")
        shortage = -stock.qty if stock.qty < 0 and buys and Decimal(move.price) > 0 else ZERO
        _receive(stock, qty, move.price)
        # qaytgan tovar (o'rtacha tannarxda kiradi) va eski sanali kirim oxirgi xarid narxini almashtirmaydi
        if not keep_price and (buys or move.job_id) and not move.is_return and not move.sale_id and Decimal(move.price) > 0 \
                and material.purchase_price != Decimal(move.price) and not _newer_receipt(move):
            material.purchase_price = move.price
            material.save(update_fields=["purchase_price"])

    elif move.type == StockMove.Type.OUT:
        if qty <= 0:
            raise ValidationError("Chiqim miqdori musbat bo'lishi kerak")
        own_reserve = ZERO
        if move.order_id:
            res = Reservation.objects.filter(order_id=move.order_id, material=material, warehouse=move.warehouse).first()
            own_reserve = res.qty if res else ZERO
        free = stock.qty - stock.reserved + min(own_reserve, qty)
        if qty > free and not allow_negative:
            raise ValidationError(f"{material}: omborda yetarli emas (mavjud {free.normalize():f})")
        move.price = stock.avg_cost or material.purchase_price
        stock.qty -= qty
        stock.save()
        if move.order_id and own_reserve:
            res.qty = max(ZERO, res.qty - qty)
            res.save()
            _recalc_reserved(material, move.warehouse)

    elif move.type == StockMove.Type.TRANSFER:
        if not move.to_warehouse_id or move.to_warehouse_id == move.warehouse_id:
            raise ValidationError("Qabul qiluvchi omborni tanlang")
        if qty <= 0 or qty > stock.available:
            raise ValidationError(f"{material}: o'tkazish uchun yetarli emas (mavjud {stock.available})")
        move.price = stock.avg_cost
        stock.qty -= qty
        stock.save()
        dst = _stock(material, move.to_warehouse)
        _receive(dst, qty, stock.avg_cost)

    elif move.type == StockMove.Type.ADJUST:
        if stock.qty + qty < 0:
            raise ValidationError("Qoldiq manfiy bo'lib qoladi")
        move.price = stock.avg_cost
        stock.qty += qty
        stock.save()

    move.save()
    if move.type == StockMove.Type.IN and shortage > 0:
        _cover_shortage(move, shortage)
    return move


def _recalc_reserved(material, warehouse):
    total = Reservation.objects.filter(material=material, warehouse=warehouse).aggregate(s=Sum("qty"))["s"] or ZERO
    Stock.objects.filter(material=material, warehouse=warehouse).update(reserved=total)


def material_need(order):
    """Smetaning faol versiyasi bo'yicha material ehtiyoji (chiqindi bilan) minus berilgani."""
    estimate = order.active_estimate
    if not estimate:
        return {}
    need = {}
    for row in estimate.materials.select_related("material"):
        need[row.material_id] = need.get(row.material_id, ZERO) + row.qty_with_waste
    issued = (
        StockMove.objects.filter(order=order, type=StockMove.Type.OUT)
        .values("material_id")
        .annotate(s=Sum("qty"))
    )
    for r in issued:
        if r["material_id"] in need:
            need[r["material_id"]] = max(ZERO, need[r["material_id"]] - r["s"])
    return need


@transaction.atomic
def reserve_for_order(order):
    """Ehtiyojni bo'sh qoldiqdan rezerv qiladi. Yetishmovchilik ro'yxatini qaytaradi."""
    from apps.production.models import PurchaseRequest

    result = []
    for material_id, need in material_need(order).items():
        material = Material.objects.get(pk=material_id)
        already = Reservation.objects.filter(order=order, material=material).aggregate(s=Sum("qty"))["s"] or ZERO
        to_reserve = need - already
        if to_reserve > 0:
            for stock in Stock.objects.select_for_update().filter(material=material).order_by("-qty"):
                if to_reserve <= 0:
                    break
                take = min(stock.available, to_reserve)
                if take <= 0:
                    continue
                res, _ = Reservation.objects.get_or_create(order=order, material=material, warehouse=stock.warehouse)
                res.qty += take
                res.save()
                _recalc_reserved(material, stock.warehouse)
                to_reserve -= take
        shortage = max(ZERO, to_reserve)
        if shortage > 0:
            PurchaseRequest.objects.update_or_create(
                order=order, material=material, status=PurchaseRequest.Status.OPEN,
                defaults={"qty": shortage, "note": f"Buyurtma {order.number} uchun yetishmaydi"},
            )
        result.append(_shortage_row(material, need, shortage))
    return result


def order_shortages(order):
    """Rezerv + bo'sh qoldiq hisobga olingan holda nima yetishmaydi (aniq miqdor bilan)."""
    rows = []
    for material_id, need in material_need(order).items():
        material = Material.objects.get(pk=material_id)
        reserved = Reservation.objects.filter(order=order, material=material).aggregate(s=Sum("qty"))["s"] or ZERO
        free = sum((s.available for s in Stock.objects.filter(material=material)), ZERO)
        shortage = max(ZERO, need - reserved - free)
        rows.append(_shortage_row(material, need, shortage))
    return rows


def _shortage_row(material, need, shortage):
    return {
        "material_id": material.id,
        "material": material.name,
        "unit": material.get_unit_display(),
        "need": str(need.quantize(Decimal("0.001"))),
        "shortage": shortage.quantize(Decimal("0.001")),
    }


def order_reserve_need(order):
    """Rezerv ehtiyoji: pozitsiyalardagi tovarlar (sotilmagan qismi) + smeta materiallari (berilmagan qismi)."""
    from apps.sales.models import Sale, SaleItem

    need = {}
    for it in order.items.select_related("product"):
        if it.product_id and it.product.is_stocked:
            need[it.product_id] = need.get(it.product_id, ZERO) + Decimal(it.qty)
    sold = (SaleItem.objects.filter(order=order, sale__status=Sale.Status.COMPLETED, product__isnull=False)
            .values("product_id").annotate(s=Sum("qty")))
    for r in sold:
        if r["product_id"] in need:
            need[r["product_id"]] = max(ZERO, need[r["product_id"]] - r["s"])
    for mid, q in material_need(order).items():
        need[mid] = need.get(mid, ZERO) + q
    return {k: v for k, v in need.items() if v > 0}


@transaction.atomic
def sync_order_reservation(order):
    """Buyurtmadagi "Rezerv" belgisiga ko'ra band qilish yoki bo'shatish (zayavka yaratmaydi).
    Belgilanmagan, topshirilgan yoki bekor qilingan buyurtmada rezerv bo'lmaydi."""
    from apps.orders.models import Order

    release_order(order)
    if not order.reserve or order.status in (Order.Status.DELIVERED, Order.Status.CANCELLED):
        return []
    rows = []
    for material_id, need in order_reserve_need(order).items():
        material = Material.objects.get(pk=material_id)
        left = need
        for stock in Stock.objects.select_for_update().filter(material=material, qty__gt=0).order_by("-qty"):
            if left <= 0:
                break
            take = min(stock.available, left)
            if take <= 0:
                continue
            res, _ = Reservation.objects.get_or_create(order=order, material=material, warehouse=stock.warehouse)
            res.qty += take
            res.save()
            _recalc_reserved(material, stock.warehouse)
            left -= take
        rows.append(_shortage_row(material, need, max(ZERO, left)))
    return rows


def release_order(order):
    for res in Reservation.objects.filter(order=order):
        material, wh = res.material, res.warehouse
        res.delete()
        _recalc_reserved(material, wh)


def default_warehouse():
    return Warehouse.objects.order_by("id").first()


def sale_unit_price(material, client=None, currency=None, day=None, data=None):
    """Tovarning sotuv narxi: mijozning narx turi, bo'lmasa standart narx turi (currency — kerakli valyuta); yo'q bo'lsa None.
    data — CostingData (narxlar oldindan yuklangan)."""
    from apps.core.money import RateNotFound, convert

    from .models import PriceType

    default = data.default_price_type if data is not None else PriceType.objects.filter(is_default=True).first()
    for pt in (client.price_type if client is not None else None, default):
        price = data.price(material, pt) if data is not None else material.price_for(pt)
        if price:
            try:
                return Decimal(convert(price, pt.currency, currency or material.currency, day or timezone.localdate()))
            except RateNotFound:
                continue
    return None


def production_price(material, client=None, day=None):
    """Ishlab chiqarishga beriladigan material narxi (material valyutasida) va turi: ("cost" | "sale").
    Sozlama "Sotuv narxi" bo'lsa-yu, tovarda sotuv narxi bo'lmasa — tannarx (ombordagi o'rtacha yoki xarid narxi)."""
    from apps.core.models import SystemSettings
    from apps.production.services import material_unit_cost

    if SystemSettings.load().production_price_source == "sale":
        price = sale_unit_price(material, client, day=day)
        if price:
            return price.quantize(Decimal("0.0001")), "sale"
    return Decimal(material_unit_cost(material) or 0).quantize(Decimal("0.0001")), "cost"


def production_service():
    """Standart "Ishlab chiqarish xizmati" (har kompaniyada bitta; kirim narxini kompaniya o'zi qo'yadi)."""
    from .models import Material

    m = Material.objects.filter(system_code="production_service").first()
    if m is None:
        m = Material.objects.create(name="Ishlab chiqarish xizmati", type=Material.Type.SERVICE, unit="m2",
                                    currency="UZS", system_code="production_service")
    return m
