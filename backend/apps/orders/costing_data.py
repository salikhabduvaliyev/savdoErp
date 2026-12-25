"""order_costing uchun ma'lumot: bir guruh buyurtmaning bog'liq yozuvlari bir nechta umumiy so'rovda o'qiladi
(har buyurtmaga alohida so'rov emas). Bitta hisob uchun yaratiladi va saqlab qo'yilmaydi — doim bazadagi holat."""
from collections import defaultdict
from copy import copy
from decimal import Decimal
from functools import cached_property

from django.db.models import Q, prefetch_related_objects

ZERO = Decimal("0")
CHUNK = 300  # bir martada shuncha buyurtma yuklanadi (xotira va so'rov hajmi uchun)

PREFETCH = (
    "estimates__materials__material__stocks", "estimates__materials__material__packs", "estimates__materials__pack", "estimates__services__operation__department", "estimates__services__employee",
    "transactions__category", "tasks__operation", "tasks__job__po_item", "tasks__job__techcard",
    "production_orders__items__process", "production_orders__items__techcard",
    "items__product__stocks", "sale_items__sale", "sales__items__product", "client__price_type",
)


class CostingData:
    def __init__(self, orders):
        self.ids = {o.pk for o in orders}
        prefetch_related_objects(list(orders), *PREFETCH)
        self._stages, self._supplies, self._techcards = {}, {}, {}

    @classmethod
    def single(cls, order):
        """Bitta buyurtma: (nusxa, ma'lumot). Nusxada — chaqiruvchining obyektida eski ma'lumot keshlanib qolmasin."""
        fresh = copy(order)
        fresh._prefetched_objects_cache = {}
        return fresh, cls([fresh])

    # --- sozlama va ma'lumotnomalar
    @cached_property
    def price_source(self):
        from apps.core.models import SystemSettings

        return SystemSettings.load().production_price_source

    @cached_property
    def production_fields(self):
        from .services import production_fields

        return production_fields()

    @cached_property
    def crew_fields(self):
        from apps.core.models import CustomField

        return list(CustomField.objects.filter(entity="order", type=CustomField.Type.EMPLOYEES).select_related("tariff", "tariff__kv_field"))

    @cached_property
    def employees(self):
        from apps.hr.models import Employee

        return list(Employee.objects.values_list("pk", "full_name"))

    @cached_property
    def service(self):
        from apps.warehouse.models import Material

        return Material.objects.filter(system_code="production_service", purchase_price__gt=0).first()

    def stages(self, process):
        if process.pk not in self._stages:
            self._stages[process.pk] = list(process.stages.select_related("operation"))
        return self._stages[process.pk]

    def last_supply(self, product):
        """Tovarning oxirgi narxli qabul qilish qatori."""
        from apps.warehouse.models import StockDoc, StockDocItem

        if product.pk not in self._supplies:
            self._supplies[product.pk] = (
                StockDocItem.objects.filter(material=product, doc__type=StockDoc.Type.SUPPLY, doc__posted=True, price__gt=0)
                .select_related("doc").order_by("-doc__date", "-id").first())
        return self._supplies[product.pk]

    def techcard_cost(self, techcard):
        """Texkarta tannarxi; hisoblab bo'lmasa (kurs yo'q va h.k.) — None."""
        from apps.production.services import techcard_cost

        if techcard.pk not in self._techcards:
            try:
                self._techcards[techcard.pk] = techcard_cost(techcard)
            except Exception:  # noqa: BLE001
                self._techcards[techcard.pk] = None
        return self._techcards[techcard.pk]

    # --- sotuv narxlari (sale_unit_price shu ikkisidan foydalanadi)
    @cached_property
    def default_price_type(self):
        from apps.warehouse.models import PriceType

        return PriceType.objects.filter(is_default=True).first()

    @cached_property
    def _prices(self):
        from apps.warehouse.models import ProductPrice

        materials = {mv.material_id for moves in self._moves.values() for mv in moves}
        return {(p, t): price for p, t, price in
                ProductPrice.objects.filter(product__in=materials).values_list("product_id", "price_type_id", "price")}

    def price(self, material, price_type):
        return self._prices.get((material.pk, price_type.pk)) if price_type else None

    # --- ishlab chiqarish va ombor
    @cached_property
    def _jobs(self):
        from apps.production.models import ProductionJob

        return list(ProductionJob.objects.filter(Q(order__in=self.ids) | Q(production_order__client_order__in=self.ids)).order_by()
                    .values("id", "order_id", "production_order_id", "production_order__client_order_id", "po_item_id", "qty", "status"))

    @cached_property
    def _started(self):
        out = defaultdict(lambda: ZERO)
        for j in self._jobs:
            if j["status"] != "cancelled":
                out[j["production_order_id"], j["po_item_id"]] += j["qty"]
        return out

    def started_qty(self, item):
        """item_started_qty bilan bir xil (texkartasiz pozitsiya uchun)."""
        from apps.production.services import _q

        return _q(self._started.get((item.production_order_id, item.pk), ZERO))

    @cached_property
    def _moves(self):
        from apps.production.services import material_moves

        owners = {j["id"]: {j["order_id"], j["production_order__client_order_id"]} for j in self._jobs}
        out = defaultdict(list)
        for mv in material_moves().filter(Q(order__in=self.ids) | Q(job__in=list(owners))).select_related("material", "job"):
            for oid in ({mv.order_id} | owners.get(mv.job_id, set())) & self.ids:
                out[oid].append(mv)
        return out

    def moves(self, order):
        """order_material_moves bilan bir xil."""
        return self._moves.get(order.pk, [])

    @cached_property
    def _sale_moves(self):
        from apps.warehouse.models import StockMove

        out = defaultdict(list)
        for mv in StockMove.objects.filter(sale__order__in=self.ids, doc__isnull=True).select_related("sale"):
            out[mv.sale_id].append(mv)
        return out

    def sale_moves(self, sales):
        return [mv for s in sales for mv in self._sale_moves.get(s.pk, [])]

    # --- ish haqi yozuvlari
    @cached_property
    def _task_pieces(self):
        from apps.hr.models import PieceworkEntry

        out = defaultdict(list)
        for p in (PieceworkEntry.objects.filter(task__order__in=self.ids).select_related("employee").order_by("-date", "-time", "id")):
            out[p.task_id].append(p)
        return out

    def task_pieces(self, task):
        return self._task_pieces.get(task.pk, [])

    @cached_property
    def _tariff_pieces(self):
        from apps.hr.models import PieceworkEntry

        out = defaultdict(list)
        for p in (PieceworkEntry.objects.filter(order__in=self.ids, task__isnull=True, estimate_service__isnull=True)
                  .select_related("employee").order_by("-date", "-time", "id")):
            out[p.order_id].append(p)
        return out

    def tariff_pieces(self, order):
        return self._tariff_pieces.get(order.pk, [])

    @cached_property
    def _estimate_pieces(self):
        from apps.hr.models import PieceworkEntry

        out = defaultdict(list)
        for p in (PieceworkEntry.objects.filter(estimate_service__estimate__order__in=self.ids)
                  .select_related("employee", "estimate_service__operation").order_by("-date", "-time", "id")):
            out[p.estimate_service.estimate_id].append(p)
        return out

    def estimate_pieces(self, estimate):
        return self._estimate_pieces.get(estimate.pk, [])


def iter_costings(orders):
    """Ro'yxatlar uchun: (buyurtma, order_costing natijasi) — guruhlab, har buyurtmaga qo'shimcha so'rovsiz."""
    from .services import order_costing

    orders = list(orders)
    for i in range(0, len(orders), CHUNK):
        part = orders[i:i + CHUNK]
        data = CostingData(part)
        for o in part:
            yield o, order_costing(o, data)
