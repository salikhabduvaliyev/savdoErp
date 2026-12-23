// Qo'llanma (saytdagi Tizim → Qo'llanma bilan bitta matn): xodim faqat o'z bo'limlari boblarini ko'radi.
// Har bo'limda rasm (raqamlangan qizil belgilar bilan), raqamli izohlar va maslahat. Rasm bosilsa kattalashadi.
import 'package:material_ui/material_ui.dart';

import '../core/api.dart';
import '../core/i18n.dart';
import '../ui/theme.dart';
import '../ui/widgets.dart';

class GuideScreen extends StatefulWidget {
  const GuideScreen({super.key});

  @override
  State<GuideScreen> createState() => _GuideScreenState();
}

class _GuideScreenState extends State<GuideScreen> {
  String q = '';

  bool _match(Map c) {
    if (q.isEmpty) return true;
    final s = q.toLowerCase();
    final parts = <String>[
      '${c['title']}',
      '${c['intro'] ?? ''}',
      for (final x in ((c['sections'] as List?) ?? []).cast<Map>()) ...['${x['h'] ?? ''}', '${x['tip'] ?? ''}', ...((x['points'] as List?) ?? []).map((p) => '$p')],
    ];
    return parts.any((p) => p.toLowerCase().contains(s) || t(p).toLowerCase().contains(s));
  }

  @override
  Widget build(BuildContext context) => Loader<Map<String, dynamic>>(
        cacheKey: 'guide',
        load: () async => ((await Api.get('/ai/guide/')) as Map).cast(),
        builder: (context, d, reload) {
          final chapters = ((d['chapters'] as List?) ?? []).cast<Map>().where(_match).toList();
          final groups = ((d['groups'] as List?) ?? []).map((g) => '$g').toList();
          return ListView(padding: const EdgeInsets.fromLTRB(16, 8, 16, 24), children: [
            TextField(
              decoration: InputDecoration(prefixIcon: const Icon(Icons.search), hintText: t("Qo'llanmadan qidirish"), isDense: true),
              onChanged: (v) => setState(() => q = v.trim()),
            ),
            if (chapters.isEmpty) Padding(padding: const EdgeInsets.only(top: 40), child: EmptyView(text: t('Hech narsa topilmadi'))),
            for (final g in groups)
              if (chapters.any((c) => c['group'] == g)) ...[
                SectionTitle(t(g)),
                Card(
                  child: Column(children: [
                    for (final c in chapters.where((c) => c['group'] == g))
                      ListTile(
                        title: Text(t('${c['title']}'), style: const TextStyle(fontWeight: FontWeight.w600)),
                        subtitle: c['who'] != null ? Text(t('${c['who']}'), style: TextStyle(color: C.muted, fontSize: 12)) : null,
                        trailing: const Icon(Icons.chevron_right),
                        onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => GuideChapterScreen(chapter: c, all: chapters))),
                      ),
                  ]),
                ),
              ],
          ]);
        },
      );
}

class GuideChapterScreen extends StatelessWidget {
  const GuideChapterScreen({super.key, required this.chapter, required this.all});

  final Map chapter;
  final List<Map> all;

  @override
  Widget build(BuildContext context) {
    final secs = ((chapter['sections'] as List?) ?? []).cast<Map>();
    final i = all.indexOf(chapter);
    final next = i >= 0 && i + 1 < all.length ? all[i + 1] : null;
    return Scaffold(
      appBar: AppBar(title: Text(t('${chapter['title']}'), maxLines: 1, overflow: TextOverflow.ellipsis)),
      body: ListView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 24), children: [
        if (chapter['who'] != null)
          Align(alignment: Alignment.centerLeft, child: Pill(t('${chapter['who']}'), color: C.primary)),
        const SizedBox(height: 8),
        Text(t('${chapter['intro'] ?? ''}'), style: const TextStyle(fontSize: 15, height: 1.4)),
        for (final s in secs) _Section(s: s),
        if (next != null) ...[
          const SizedBox(height: 16),
          OutlinedButton.icon(
            onPressed: () => Navigator.pushReplacement(context, MaterialPageRoute(builder: (_) => GuideChapterScreen(chapter: next, all: all))),
            icon: const Icon(Icons.arrow_forward),
            label: Text(t('${next['title']}'), overflow: TextOverflow.ellipsis),
          ),
        ],
      ]),
    );
  }
}

class _Section extends StatelessWidget {
  const _Section({required this.s});

  final Map s;

  @override
  Widget build(BuildContext context) {
    final points = ((s['points'] as List?) ?? []).map((p) => t('$p')).toList();
    final shot = s['shot'] as Map?;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      SectionTitle(t('${s['h'] ?? ''}')),
      if (shot != null) ...[
        GestureDetector(
          onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => _ShotViewer(shot: shot, title: t('${s['caption'] ?? s['h'] ?? ''}')))),
          child: _Shot(shot: shot),
        ),
        if (s['caption'] != null)
          Padding(padding: const EdgeInsets.only(top: 4), child: Text(t('${s['caption']}'), style: TextStyle(color: C.muted, fontSize: 12))),
        const SizedBox(height: 10),
      ],
      for (var n = 0; n < points.length; n++)
        Padding(
          padding: const EdgeInsets.only(bottom: 10),
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            _Num(n + 1),
            const SizedBox(width: 10),
            Expanded(child: _Point(text: points[n])),
          ]),
        ),
      if (s['tip'] != null)
        Container(
          padding: const EdgeInsets.all(12),
          decoration: BoxDecoration(color: C.amberBg, borderRadius: BorderRadius.circular(10)),
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Icon(Icons.info_outline, size: 18, color: C.amber),
            const SizedBox(width: 8),
            Expanded(child: Text(t('${s['tip']}'), style: TextStyle(color: C.amber, height: 1.35))),
          ]),
        ),
    ]);
  }
}

/// "Nomi — izoh": nomi qalin (saytdagi kabi)
class _Point extends StatelessWidget {
  const _Point({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    final i = text.indexOf(' — ');
    final style = const TextStyle(fontSize: 14.5, height: 1.4);
    if (i <= 0 || i > 60) return Text(text, style: style);
    return Text.rich(TextSpan(style: style, children: [
      TextSpan(text: text.substring(0, i), style: const TextStyle(fontWeight: FontWeight.w700)),
      TextSpan(text: text.substring(i)),
    ]));
  }
}

class _Num extends StatelessWidget {
  const _Num(this.n, {this.size = 22});

  final int n;
  final double size;

  @override
  Widget build(BuildContext context) => Container(
        width: size,
        height: size,
        alignment: Alignment.center,
        decoration: BoxDecoration(color: C.red, shape: BoxShape.circle, border: Border.all(color: Colors.white, width: 1.5)),
        child: Text('$n', style: TextStyle(color: Colors.white, fontSize: size * 0.55, fontWeight: FontWeight.w800)),
      );
}

/// Rasm va uning ustidagi raqamlangan belgilar (joylari foizda — har o'lchamda to'g'ri tushadi)
class _Shot extends StatelessWidget {
  const _Shot({required this.shot, this.radius = 10});

  final Map shot;
  final double radius;

  @override
  Widget build(BuildContext context) {
    final w = (shot['w'] as num?)?.toDouble() ?? 16, h = (shot['h'] as num?)?.toDouble() ?? 10;
    final marks = (shot['marks'] as List?) ?? [];
    return ClipRRect(
      borderRadius: BorderRadius.circular(radius),
      child: AspectRatio(
        aspectRatio: w / h,
        child: LayoutBuilder(builder: (context, box) {
          return Stack(children: [
            Positioned.fill(
              child: Image.network(
                '${Api.base}${shot['url']}',
                fit: BoxFit.cover,
                errorBuilder: (_, __, ___) => Container(color: C.surface2, alignment: Alignment.center, child: Icon(Icons.image_not_supported_outlined, color: C.muted)),
                loadingBuilder: (_, child, p) => p == null ? child : Container(color: C.surface2),
              ),
            ),
            for (var i = 0; i < marks.length; i++)
              if (marks[i] is Map) ...[
                Positioned(
                  left: box.maxWidth * toD(marks[i]['x']) / 100,
                  top: box.maxHeight * toD(marks[i]['y']) / 100,
                  width: box.maxWidth * toD(marks[i]['w']) / 100,
                  height: box.maxHeight * toD(marks[i]['h']) / 100,
                  child: IgnorePointer(
                    child: Container(decoration: BoxDecoration(border: Border.all(color: C.red, width: 1.5), borderRadius: BorderRadius.circular(3))),
                  ),
                ),
                Positioned(
                  left: (box.maxWidth * toD(marks[i]['x']) / 100 - 8).clamp(0, box.maxWidth - 18),
                  top: (box.maxHeight * toD(marks[i]['y']) / 100 - 8).clamp(0, box.maxHeight - 18),
                  child: _Num(i + 1, size: 18),
                ),
              ],
          ]);
        }),
      ),
    );
  }
}

double toD(dynamic v) => (v as num?)?.toDouble() ?? 0;

class _ShotViewer extends StatelessWidget {
  const _ShotViewer({required this.shot, required this.title});

  final Map shot;
  final String title;

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: Text(title, maxLines: 1, overflow: TextOverflow.ellipsis)),
        body: InteractiveViewer(
          maxScale: 5,
          child: Center(child: _Shot(shot: shot, radius: 0)),
        ),
      );
}
