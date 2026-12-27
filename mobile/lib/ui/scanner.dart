// Shtrix-kod skaneri: kamera ochiladi, kod o'qilgach darhol qaytadi. Kamera bo'lmasa yoki kod o'qilmasa — qo'lda kiritish.
import 'dart:async';

import 'package:material_ui/material_ui.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

import '../core/api.dart';
import '../core/i18n.dart';
import 'theme.dart';
import 'widgets.dart';

/// Kodni o'qiydi: shtrix-kod yoki QR matni. null — bekor qilindi.
Future<String?> scanCode(BuildContext context, {String? title}) =>
    Navigator.push<String>(context, MaterialPageRoute(fullscreenDialog: true, builder: (_) => _ScanPage(title: title)));

class _ScanPage extends StatefulWidget {
  const _ScanPage({this.title});

  final String? title;

  @override
  State<_ScanPage> createState() => _ScanPageState();
}

class _ScanPageState extends State<_ScanPage> {
  final controller = MobileScannerController(detectionSpeed: DetectionSpeed.noDuplicates);
  bool done = false;

  @override
  void dispose() {
    controller.dispose();
    super.dispose();
  }

  void _return(String code) {
    if (done || code.trim().isEmpty) return;
    done = true;
    Navigator.pop(context, code.trim());
  }

  Future<void> _manual() async {
    final text = TextEditingController();
    final code = await showDialog<String>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(t('Kodni kiriting')),
        content: TextField(controller: text, autofocus: true, decoration: InputDecoration(hintText: t('Shtrix-kod, artikul yoki kod')),
            onSubmitted: (v) => Navigator.pop(ctx, v)),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: Text(t('Bekor qilish'))),
          FilledButton(onPressed: () => Navigator.pop(ctx, text.text), child: Text(t('Qidirish'))),
        ],
      ),
    );
    if (code != null) _return(code);
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: Colors.black,
      appBar: AppBar(
        backgroundColor: Colors.black,
        foregroundColor: Colors.white,
        title: Text(widget.title ?? t('Skaner'), style: const TextStyle(color: Colors.white)),
        actions: [
          IconButton(tooltip: t('Chiroq'), onPressed: () => controller.toggleTorch(), icon: const Icon(Icons.flashlight_on_outlined)),
        ],
      ),
      body: Stack(children: [
        MobileScanner(
          controller: controller,
          onDetect: (c) {
            final v = c.barcodes.map((b) => b.rawValue).whereType<String>().firstOrNull;
            if (v != null) _return(v);
          },
          errorBuilder: (context, error) => Center(
            child: Padding(
              padding: const EdgeInsets.all(24),
              child: Text(
                error.errorCode == MobileScannerErrorCode.permissionDenied
                    ? t("Kameraga ruxsat berilmagan. Telefon sozlamalarida ilovaga kamera ruxsatini bering yoki kodni qo'lda kiriting.")
                    : t("Kamerani ochib bo'lmadi. Kodni qo'lda kiriting."),
                textAlign: TextAlign.center,
                style: const TextStyle(color: Colors.white),
              ),
            ),
          ),
        ),
        // ramka: kodni shu yerga to'g'rilash
        Center(
          child: Container(
            width: 260,
            height: 160,
            decoration: BoxDecoration(border: Border.all(color: Colors.white, width: 2), borderRadius: BorderRadius.circular(16)),
          ),
        ),
        Positioned(
          left: 16,
          right: 16,
          bottom: 24,
          child: SafeArea(
            child: Column(mainAxisSize: MainAxisSize.min, children: [
              Text(t("Shtrix-kodni ramkaga to'g'rilang"), style: const TextStyle(color: Colors.white, fontSize: 15)),
              const SizedBox(height: 12),
              OutlinedButton.icon(
                style: OutlinedButton.styleFrom(foregroundColor: Colors.white, side: const BorderSide(color: Colors.white54)),
                onPressed: _manual,
                icon: const Icon(Icons.keyboard_outlined),
                label: Text(t("Qo'lda kiritish")),
              ),
            ]),
          ),
        ),
      ]),
    );
  }
}

/// Tovarni kod bo'yicha topish: avval shtrix-kod / kod / artikul aniq mos kelgani, bo'lmasa — qidiruvdagi yagona natija.
Future<Map<String, dynamic>?> findProduct(BuildContext context, String code) async {
  try {
    final r = await Api.get('/warehouse/products/', query: {'search': code, 'is_active': 'true'});
    final list = ((r is Map ? r['results'] : r) as List).map((e) => (e as Map).cast<String, dynamic>()).toList();
    // upakovka shtrix-kodi (quti ...) — tovar shu upakovka bilan qo'shiladi
    final packed = list.where((p) => (p['packs'] as List? ?? []).any((x) => '${(x as Map)['barcode'] ?? ''}' == code)).toList();
    if (packed.isNotEmpty) return packed.first..addAll(_scannedPack(packed.first, code));
    final exact = list.where((p) => [p['barcode'], p['code'], p['sku']].any((v) => '${v ?? ''}' == code)).toList();
    if (exact.isNotEmpty) return exact.first;
    if (list.length == 1) return list.first;
    if (context.mounted) toast(context, t('«{q}» kodli tovar topilmadi', {'q': code}), error: true);
  } on ApiError catch (e) {
    if (context.mounted) toast(context, e.message, error: true);
  }
  return null;
}

Map<String, dynamic> _scannedPack(Map<String, dynamic> p, String code) {
  for (final x in (p['packs'] as List? ?? [])) {
    if ('${(x as Map)['barcode'] ?? ''}' == code) return {'_pack': x['id']};
  }
  return {};
}

/// Tovar tanlash: qidiruv + skaner tugmasi (xizmatlar chiqmaydi — omborda qoldig'i yo'q).
Future<Map<String, dynamic>?> pickProduct(BuildContext context) => showModalBottomSheet<Map<String, dynamic>>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      // klaviatura ochilsa varaq qisqaradi — pastki natijalar klaviatura ortida qolmaydi
      builder: (ctx) => Padding(
          padding: EdgeInsets.only(bottom: MediaQuery.of(ctx).viewInsets.bottom),
          child: SizedBox(height: MediaQuery.of(ctx).size.height * .85, child: const _ProductPicker())),
    );

class _ProductPicker extends StatefulWidget {
  const _ProductPicker();

  @override
  State<_ProductPicker> createState() => _ProductPickerState();
}

class _ProductPickerState extends State<_ProductPicker> {
  final q = TextEditingController();
  int stamp = 0;
  Timer? _debounce;

  @override
  void dispose() {
    _debounce?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Column(children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 4, 16, 8),
        child: TextField(
          controller: q,
          autofocus: true,
          decoration: InputDecoration(
            prefixIcon: const Icon(Icons.search),
            hintText: t('Tovar nomi yoki kodi'),
            suffixIcon: IconButton(
              tooltip: t('Skaner'),
              icon: const Icon(Icons.qr_code_scanner),
              onPressed: () async {
                final code = await scanCode(context);
                if (code == null || !context.mounted) return;
                final p = await findProduct(context, code);
                if (p != null && context.mounted) Navigator.pop(context, p);
              },
            ),
          ),
          onSubmitted: (_) => setState(() => stamp++),
          onChanged: (_) {
            _debounce?.cancel();
            _debounce = Timer(const Duration(milliseconds: 350), () => setState(() => stamp++));
          },
        ),
      ),
      Expanded(
        child: Loader<List<dynamic>>(
          key: ValueKey(stamp),
          load: () async {
            if (q.text.trim().isEmpty) return [];
            final r = await Api.get('/warehouse/products/', query: {'search': q.text.trim(), 'is_active': 'true'});
            return ((r is Map ? r['results'] : r) as List).where((p) => p['type'] != 'service').take(50).toList();
          },
          isEmpty: (l) => l.isEmpty,
          empty: EmptyView(text: q.text.trim().isEmpty ? t('Nomini yozing yoki skaner bilan o\'qing') : t('Tovar topilmadi')),
          builder: (context, list, reload) => ListView.separated(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 24),
            itemCount: list.length,
            separatorBuilder: (_, __) => const SizedBox(height: 6),
            itemBuilder: (context, i) {
              final p = (list[i] as Map).cast<String, dynamic>();
              return Card(
                child: ListTile(
                  title: Text('${p['name']}', style: const TextStyle(fontWeight: FontWeight.w600)),
                  subtitle: Text([if ('${p['code'] ?? ''}'.isNotEmpty) p['code'], if ('${p['sku'] ?? ''}'.isNotEmpty) p['sku'], t('${p['unit_display'] ?? ''}')]
                      .join(' · ')),
                  trailing: p['stock_qty'] == null ? null : Text(t('qoldiq {n}', {'n': '${p['stock_qty']}'.replaceAll(RegExp(r'\.?0+$'), '')}),
                      style: TextStyle(color: C.muted, fontSize: 12)),
                  onTap: () => Navigator.pop(context, p),
                ),
              );
            },
          ),
        ),
      ),
    ]);
  }
}
