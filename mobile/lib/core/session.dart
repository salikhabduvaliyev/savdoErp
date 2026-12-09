// Kirgan foydalanuvchi: token (telefonning xavfsiz xotirasida), /api/auth/me/ — rol huquqlari, filiallar, kompaniya holati.
// Menyu va tugmalar shu huquqlardan quriladi — saytdagi qoida bilan bir xil: ruxsat yo'q narsa ko'rinmaydi.
import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api.dart';
import 'i18n.dart';

class Session extends ChangeNotifier {
  static final Session I = Session._();
  Session._() {
    Api.onTokens = (a, r) async {
      if (_remember && r != null) await _store.write(key: 'refresh', value: r);
    };
    Api.onUnauthorized = () async => logout();
  }

  final _store = const FlutterSecureStorage();
  bool _remember = true;
  Map<String, dynamic>? me;

  bool get loggedIn => me != null;
  Map<String, dynamic> get perms => (me?['permissions'] as Map?)?.cast<String, dynamic>() ?? {};
  Map<String, dynamic> get company => (me?['company'] as Map?)?.cast<String, dynamic>() ?? {};
  bool get readOnly => company['read_only'] == true;
  bool get isAdmin => me?['is_company_admin'] == true;
  Map<String, dynamic>? get employee => (me?['employee'] as Map?)?.cast<String, dynamic>();
  List<Map<String, dynamic>> get branches => ((me?['available_branches'] as List?) ?? []).map((e) => (e as Map).cast<String, dynamic>()).toList();
  bool get branchLimited => me?['branch_limited'] == true;

  /// can('orders') — ko'rish; can('orders.payments', 'create')
  bool can(String key, [String action = 'view']) {
    final p = perms[key];
    return p is Map && p[action] == true;
  }

  String scope(String key) => (perms[key] is Map ? perms[key]['scope'] : null) as String? ?? 'all';

  /// Ilova ochilganda: saqlangan til, filial va token bilan avtomatik kirish.
  Future<void> restore() async {
    final prefs = await SharedPreferences.getInstance();
    await loadLang(prefs.getString('lang') ?? 'uz');
    themeMode = prefs.getString('theme') ?? 'system';
    reportCur = prefs.getString('report_cur');
    tabs = prefs.getStringList('tabs');
    final b = prefs.getInt('branch');
    Api.branch = b;
    final r = await _store.read(key: 'refresh');
    if (r == null) return;
    Api.refresh = r;
    try {
      await _loadMe(); // access yo'q — 401, refresh bilan yangilanadi
    } on ApiError catch (e) {
      if (!e.network) await logout(); // tarmoq bo'lmasa — token qoladi, ekran xato ko'rsatadi
      rethrow;
    }
  }

  Future<void> login(String username, String password, bool remember) async {
    final j = await Api.post('/auth/login/', {'username': username.trim(), 'password': password}) as Map<String, dynamic>;
    Api.access = j['access'] as String?;
    Api.refresh = j['refresh'] as String?;
    _remember = remember;
    if (remember) {
      await _store.write(key: 'refresh', value: Api.refresh);
    } else {
      await _store.delete(key: 'refresh');
    }
    await _loadMe();
  }

  Future<void> _loadMe() async {
    final m = await Api.get('/auth/me/') as Map<String, dynamic>;
    me = m;
    // saqlangan filial endi ruxsat etilmagan bo'lsa — tashlanadi
    final ids = branches.map((b) => b['id']).toSet();
    if (Api.branch != null && !ids.contains(Api.branch)) await setBranch(null, notify: false);
    if (Api.branch == null && branchLimited && branches.isNotEmpty) await setBranch(branches.first['id'] as int, notify: false);
    notifyListeners();
  }

  Future<void> reloadMe() => _loadMe();

  Future<void> setBranch(int? id, {bool notify = true}) async {
    Api.branch = id;
    final prefs = await SharedPreferences.getInstance();
    if (id == null) {
      await prefs.remove('branch');
    } else {
      await prefs.setInt('branch', id);
    }
    if (notify) notifyListeners();
  }

  String get branchName {
    if (Api.branch == null) return t('Barcha filiallar');
    return branches.firstWhere((b) => b['id'] == Api.branch, orElse: () => {'name': t('Filial')})['name'] as String;
  }

  /// Rejim: system | light | dark (saytdagi bilan bir xil)
  String themeMode = 'system';

  Future<void> setTheme(String mode) async {
    themeMode = mode;
    (await SharedPreferences.getInstance()).setString('theme', mode);
    notifyListeners();
  }

  /// Hisobot valyutasi (saytdagi "so'm | USD" bilan bir xil qoida): balans, qarz, akt-sverka va jamilar bitta valyutada,
  /// boshqa valyutadagi hujjatlar bugungi kurs bo'yicha o'giriladi. null — kompaniyaning asosiy valyutasi.
  String? reportCur;

  /// API uchun: ?display=… (BASE — server asosiy valyutani o'zi oladi)
  String get display => reportCur ?? 'BASE';

  Future<void> setReportCur(String? code) async {
    reportCur = code;
    final prefs = await SharedPreferences.getInstance();
    code == null ? await prefs.remove('report_cur') : await prefs.setString('report_cur', code);
    notifyListeners();
  }

  /// Telefon rejimi (tizim) o'zgarganda — ekranlar qayta quriladi
  void refreshLook() => notifyListeners();

  /// Pastki menyu: foydalanuvchi tanlagan bo'limlar (null — rolga qarab avtomatik)
  List<String>? tabs;

  Future<void> setTabs(List<String>? ids) async {
    tabs = ids;
    final prefs = await SharedPreferences.getInstance();
    ids == null ? await prefs.remove('tabs') : await prefs.setStringList('tabs', ids);
    notifyListeners();
  }

  Future<void> setLang(String code) async {
    await loadLang(code);
    (await SharedPreferences.getInstance()).setString('lang', code);
    notifyListeners();
  }

  Future<void> logout() async {
    await _store.delete(key: 'refresh');
    Api.access = null;
    Api.refresh = null;
    me = null;
    notifyListeners();
  }
}
