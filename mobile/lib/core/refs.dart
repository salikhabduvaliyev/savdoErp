// Ma'lumotnomalar ombori: kassalar, xarajat moddalari, xodimlar, sozlamalar — bir marta yuklanadi va xotirada turadi.
// Har formada qayta so'ralmaydi. Kassa qoldig'i o'zgaradi — pul yozilgach Refs.changed() chaqiriladi.
// Filial almashsa yoki chiqilsa — hammasi tozalanadi (kalit filial bilan).
// Oxirgi tanlovlar (kassa, modda) telefonda eslab qolinadi: keyingi safar o'zi tanlanib turadi.
import 'package:shared_preferences/shared_preferences.dart';

import 'api.dart';
import 'models.dart';

class Refs {
  static final _mem = <String, ({DateTime at, Object data})>{};

  static Future<T> _get<T>(String key, Future<T> Function() load, {Duration ttl = const Duration(minutes: 10), bool fresh = false}) async {
    final k = '$key|${Api.branch}';
    final hit = _mem[k];
    if (!fresh && hit != null && DateTime.now().difference(hit.at) < ttl && hit.data is T) return hit.data as T;
    final d = await load();
    _mem[k] = (at: DateTime.now(), data: d as Object);
    return d;
  }

  static void clear() => _mem.clear();

  /// Pul harakati yozilgach — qoldiqlar eskirdi
  static void changed() => _mem.removeWhere((k, _) => k.startsWith('accounts|'));

  /// Faol kassa va bank hisoblari: asosiy valyuta (so'm) birinchi, kassa bankdan oldin
  static Future<List<Account>> accounts({bool fresh = false}) => _get('accounts', () async {
        final r = await Api.get('/finance/accounts/');
        final list = ((r is Map ? r['results'] : r) as List).map((e) => Account.fromJson((e as Map).cast())).where((a) => a.active).toList()
          // asosiy valyuta birinchi, ichida — kassa bankdan oldin (telefonda ko'pincha naqd pul yoziladi)
          ..sort((a, b) => ((a.currency == 'UZS' ? 0 : 2) + (a.isBank ? 1 : 0)).compareTo((b.currency == 'UZS' ? 0 : 2) + (b.isBank ? 1 : 0)));
        return list;
      }, ttl: const Duration(minutes: 1), fresh: fresh);

  static Future<List<Category>> categories() => _get('categories', () async {
        final r = await Api.get('/finance/categories/');
        return ((r is Map ? r['results'] : r) as List).map((e) => Category.fromJson((e as Map).cast())).toList();
      });

  /// Tanlash uchun xodimlar (ism va lavozim — maoshsiz)
  static Future<List<Map<String, dynamic>>> employees() => _get('employees', () async {
        final r = await Api.get('/hr/employees-lookup/') as List;
        return r.map((e) => (e as Map).cast<String, dynamic>()).where((e) => e['active'] != false).toList();
      });

  /// Tanlash uchun foydalanuvchilar (sotuvchi, operator)
  static Future<List<Map<String, dynamic>>> users() => _get('users', () async {
        final r = await Api.get('/auth/users-lookup/') as List;
        return r.map((e) => (e as Map).cast<String, dynamic>()).toList();
      });

  /// Hamma xodimlar (ishdan ketganlar ham — oldin tanlangani nomi bilan ko'rinsin)
  static Future<List<Map<String, dynamic>>> allEmployees() => _get('all-employees', () async {
        final r = await Api.get('/hr/employees-lookup/') as List;
        return r.map((e) => (e as Map).cast<String, dynamic>()).toList();
      });

  /// Qo'shimcha maydonlar: entity = order | counterparty | sale
  static Future<List<Map<String, dynamic>>> customFields(String entity) => _get('cf-$entity', () async {
        final r = await Api.get('/core/custom-fields/', query: {'entity': entity});
        return ((r is Map ? r['results'] : r) as List).map((e) => (e as Map).cast<String, dynamic>()).toList();
      });

  static Future<List<Map<String, dynamic>>> priceTypes() => _get('price-types', () async {
        final r = await Api.get('/warehouse/price-types/');
        return ((r is Map ? r['results'] : r) as List).map((e) => (e as Map).cast<String, dynamic>()).toList();
      });

  /// Buyurtma holatlari (sozlanadigan ustunlar)
  static Future<List<Map<String, dynamic>>> orderStates() => _get('order-states', () async {
        final r = await Api.get('/orders/states/');
        return ((r is Map ? r['results'] : r) as List).map((e) => (e as Map).cast<String, dynamic>()).toList();
      });

  /// Sozlamalar: valyutalar, holatlar, asosiy valyuta (/core/meta/)
  static Future<Map<String, dynamic>> meta() => _get('meta', () async => ((await Api.get('/core/meta/')) as Map).cast<String, dynamic>());

  /// Faol valyutalar: [(kod, belgi)] — asosiy valyuta birinchi
  static Future<List<(String, String)>> currencies() async {
    final m = await meta();
    final base = '${m['default_currency'] ?? 'UZS'}';
    final list = [for (final c in (m['currencies'] as List? ?? [])) ('${c['value']}', '${c['label']}')];
    list.sort((a, b) => a.$1 == base ? -1 : (b.$1 == base ? 1 : 0));
    return list.isEmpty ? [('UZS', "so'm")] : list;
  }

  static Future<String> baseCurrency() async => '${(await meta())['default_currency'] ?? 'UZS'}';

  // ---------------------------------------------------------------- oxirgi tanlovlar
  static Future<int?> lastInt(String key) async => (await SharedPreferences.getInstance()).getInt('last.$key');

  static Future<void> remember(String key, int? v) async {
    final p = await SharedPreferences.getInstance();
    v == null ? await p.remove('last.$key') : await p.setInt('last.$key', v);
  }
}
