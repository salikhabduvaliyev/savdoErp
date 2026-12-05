# Akfa ERP — Android ilova (Flutter)

Maket: `docs/ux/mobil-ilova.html`. Ilovada lokal baza yo'q — har ekran saytdagi o'sha API'dan (`/api/...`) jonli oladi:
o'sha login, rollar, filiallar va huquqlar.

## Server manzili qayerdan olinadi

APK ichida server manzili qattiq yozilmaydi. Ilova ishga tushganda repo ildizidagi **`mobile-config.json`** ni o'qiydi
(GitHub, serverdan mustaqil):

```json
{ "api": "https://...", "min_version": "1.0.0", "latest_version": "1.0.0", "apk_url": "https://.../download/akfa-erp.apk", "notes": "" }
```

- **Server ko'chsa** — faqat `api` ni o'zgartirib, `main` ga push qiling. ~5 daqiqada hamma telefonga yetadi, APK qayta chiqmaydi.
- Fayl ochilmasa — oxirgi saqlangan nusxa, u ham bo'lmasa — `lib/config.dart` dagi zaxira manzil.
- `min_version` — bundan eski APK "Yangi versiya chiqdi" oynasini ko'rsatadi va ishlamaydi (API o'zgarganda).
- `latest_version` — yangi versiya bor, lekin majburiy emas: eslatma chiqadi.

## Yig'ish

```bash
flutter pub get
flutter test
flutter build apk --release        # build/app/outputs/flutter-apk/app-release.apk
```

Sinov (emulator, lokal backend): `flutter run --dart-define=API=http://10.0.2.2:8001`

## Chiqarish (APK saytdan)

1. `pubspec.yaml` da `version` ni oshiring (masalan `1.1.0+2`) va APK yig'ing.
2. APK'ni serverga `backend/downloads/akfa-erp.apk` nomi bilan yuklang (repoga kirmaydi). Sayt uni `/download/akfa-erp.apk` dan beradi.
3. `mobile-config.json` da `latest_version` ni yangilang; API o'zgargan bo'lsa — `min_version` ni ham.

Rus tili: `assets/ru.json` — `frontend/src/locales/ru.json` nusxasi (sayt lug'ati o'zgarsa, qayta nusxalang),
`assets/ru_mobile.json` — faqat ilovadagi matnlar.
