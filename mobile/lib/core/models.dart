// Aniq turli modellar: serverdagi maydon nomi faqat shu yerda yoziladi (ekranlarda x['...'] emas).
// Yangi ekranlar shu modellar bilan ishlaydi; eskilari tegilganda bosqichma-bosqich o'tkaziladi.
import 'fmt.dart';

int? _int(dynamic v) => v is int ? v : int.tryParse('${v ?? ''}');
String? _str(dynamic v) => v == null || '$v'.isEmpty ? null : '$v';

/// Kassa yoki bank hisobi
class Account {
  Account({required this.id, required this.name, required this.kind, required this.currency, this.branchName, this.balance, this.active = true});

  factory Account.fromJson(Map<String, dynamic> j) => Account(
        id: j['id'] as int,
        name: '${j['name']}',
        kind: '${j['kind'] ?? 'cash'}',
        currency: '${j['currency'] ?? 'UZS'}',
        branchName: _str(j['branch_name']),
        balance: j['balance'] == null ? null : toNum(j['balance']), // qoldiqni ko'rish huquqi bo'lmasa — null
        active: j['is_active'] != false,
      );

  final int id;
  final String name;
  final String kind; // cash | bank
  final String currency;
  final String? branchName;
  final double? balance;
  final bool active;

  bool get isBank => kind == 'bank';
  String get fullName => branchName == null ? name : '$name · $branchName';
}

/// Xarajat moddasi
class Category {
  Category({required this.id, required this.name, this.affectsProfit = true, this.isTax = false});

  factory Category.fromJson(Map<String, dynamic> j) =>
      Category(id: j['id'] as int, name: '${j['name']}', affectsProfit: j['affects_profit'] != false, isTax: j['is_tax'] == true);

  final int id;
  final String name;
  final bool affectsProfit;
  final bool isTax;
}

/// Pul harakati (kirim/chiqim orderi, bank to'lovi, ko'chirish)
class Tx {
  Tx(this.j);

  final Map<String, dynamic> j;

  int get id => j['id'] as int;
  int? get number => _int(j['number']);
  String get date => '${j['date']}';
  String? get time => _str(j['time']);
  String get kind => '${j['kind']}';
  String get kindDisplay => '${j['kind_display'] ?? ''}';
  String get docType => '${j['doc_type'] ?? ''}';
  bool get isIn => j['direction'] == 'in';
  bool get isTransfer => kind.startsWith('transfer');
  double get amount => toNum(j['amount']);
  String get currency => '${j['currency'] ?? 'UZS'}';
  int get account => j['account'] as int;
  String get accountName => '${j['account_name'] ?? ''}';
  String? get pairAccount => _str(j['pair_account']);
  String? get counterparty => _str(j['counterparty']);
  int? get client => _int(j['client']);
  int? get supplier => _int(j['supplier']);
  int? get employee => _int(j['employee']);
  int? get category => _int(j['category']);
  String? get categoryName => _str(j['category_name']);
  int? get order => _int(j['order']);
  int? get orderNumber => _int(j['order_number']);
  int? get sale => _int(j['sale']);
  int? get saleNumber => _int(j['sale_number']);
  int? get stockDoc => _int(j['stock_doc']);
  int? get stockDocNumber => _int(j['stock_doc_number']);
  String? get orderAmount => _str(j['order_amount']);
  String get description => '${j['description'] ?? ''}';
  String? get accrualDate => _str(j['accrual_date']);
}
