"""Upakovka (MoySklad "Упаковки") — hujjat qatorlari uchun umumiy serializer qismi va nusxa ko'chirish."""
from decimal import Decimal

from rest_framework import serializers

PACK_FIELDS = ["pack", "pack_name", "pack_factor", "pack_qty", "pack_price", "packs"]


def pack_list(product):
    """Tovarning upakovkalari: [{id, name, factor}] (prefetch bo'lsa so'rovsiz)."""
    if product is None:
        return []
    return [{"id": p.id, "name": p.name, "factor": str(p.factor)} for p in product.packs.all()]


def pack_copy(it, qty=None):
    """Asos hujjat qatoridan upakovkani ko'chirish (buyurtma → sotuv, sotuv → qaytarish ...).
    Qisman miqdor (qty asosdagidan farq qilsa) — asosiy birlikda qoladi."""
    if not it.pack_id or (qty is not None and Decimal(qty) != Decimal(it.qty)):
        return {}
    return {"pack_id": it.pack_id, "pack_qty": it.pack_qty, "pack_price": it.pack_price}


class UnitPackMixin(serializers.Serializer):
    """Faqat miqdorli qator (smeta/texkarta materiali): pack + pack_qty; qty asosiy birlikda hisoblanadi.
    Eski mijoz faqat qty yuborsa — asosiy birlikka o'tadi."""

    product_field = "material"
    pack_name = serializers.CharField(source="pack.name", read_only=True, default=None)
    pack_factor = serializers.DecimalField(source="pack.factor", max_digits=14, decimal_places=4, read_only=True, default=None)
    packs = serializers.SerializerMethodField()

    def get_packs(self, obj):
        return pack_list(getattr(obj, self.product_field, None))

    def validate_unit_pack(self, attrs):
        inst = getattr(self, "instance", None)
        if "pack" not in attrs and "pack_qty" not in attrs:
            if "qty" in attrs:
                attrs["pack"], attrs["pack_qty"] = None, None
            return attrs
        pack = attrs.get("pack", getattr(inst, "pack", None) if inst is not None and not isinstance(inst, list) else None)
        if not pack:
            attrs["pack"], attrs["pack_qty"] = None, None
            return attrs
        product = attrs.get(self.product_field) or (getattr(inst, self.product_field, None) if inst is not None and not isinstance(inst, list) else None)
        if product is None or pack.product_id != product.id:
            raise serializers.ValidationError({"pack": "Upakovka shu tovarniki emas"})
        pq = attrs.get("pack_qty", getattr(inst, "pack_qty", None) if inst is not None and not isinstance(inst, list) else None)
        if pq is None or pq <= 0:
            raise serializers.ValidationError({"pack_qty": "Miqdor musbat bo'lishi kerak"})
        attrs["pack"], attrs["pack_qty"] = pack, pq
        attrs["qty"] = (pq * pack.factor).quantize(Decimal("0.001"))
        return attrs


class PackLineMixin(serializers.Serializer):
    """`product_field` — qatordagi tovar maydoni nomi (product yoki material)."""

    product_field = "product"
    pack_name = serializers.CharField(source="pack.name", read_only=True, default=None)
    pack_factor = serializers.DecimalField(source="pack.factor", max_digits=14, decimal_places=4, read_only=True, default=None)
    packs = serializers.SerializerMethodField()

    def get_packs(self, obj):
        return pack_list(getattr(obj, self.product_field, None))

    def validate_pack_fields(self, attrs):
        pack = attrs.get("pack")
        if not pack:
            attrs["pack"], attrs["pack_qty"], attrs["pack_price"] = None, None, None
            return attrs
        product = attrs.get(self.product_field)
        if product is None or pack.product_id != product.id:
            raise serializers.ValidationError({"pack": "Upakovka shu tovarniki emas"})
        pq = attrs.get("pack_qty")
        if pq is None or pq <= 0:
            raise serializers.ValidationError({"pack_qty": "Miqdor musbat bo'lishi kerak"})
        pp = attrs.get("pack_price") or Decimal("0")
        if pp < 0:
            raise serializers.ValidationError({"pack_price": "Narx manfiy bo'lmaydi"})
        attrs["pack_price"] = pp
        # asosiy birlikdagi qiymatlar — tekshiruvlar va saqlash shular bo'yicha (model ham qayta hisoblaydi)
        attrs["qty"] = (pq * pack.factor).quantize(Decimal("0.001"))
        attrs["price"] = (pp / pack.factor).quantize(Decimal("0.0001"))
        return attrs
