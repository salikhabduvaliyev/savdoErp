import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

// main.dart dagi kabi: bo'sh joyga bosish klaviaturani yopadi, tugma esa o'z bosilishini oladi
Widget _app(Widget body) => MaterialApp(
      builder: (context, child) => GestureDetector(
        behavior: HitTestBehavior.translucent,
        onTap: () => FocusManager.instance.primaryFocus?.unfocus(),
        child: child,
      ),
      home: Scaffold(body: body),
    );

void main() {
  testWidgets("bo'sh joyga bosilsa fokus ketadi, tugma ishlaydi", (t) async {
    var pressed = 0;
    final focus = FocusNode();
    await t.pumpWidget(_app(Column(children: [
      TextField(focusNode: focus),
      ElevatedButton(onPressed: () => pressed++, child: const Text('ok')),
      const SizedBox(height: 300, child: Text('bo\'sh')),
    ])));
    await t.tap(find.byType(TextField));
    await t.pump();
    expect(focus.hasFocus, true);
    await t.tap(find.text('ok'));
    await t.pump();
    expect(pressed, 1);
    expect(focus.hasFocus, true); // tugma bosilganda klaviatura yopilmaydi
    await t.tap(find.text("bo'sh"));
    await t.pump();
    expect(focus.hasFocus, false);
  });
}
