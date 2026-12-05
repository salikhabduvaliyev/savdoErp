import java.util.Properties

// Release imzo kaliti repodan tashqarida: C:/Users/<user>/.akfa-release.properties (yoki AKFA_SIGNING muhit o'zgaruvchisi).
// Kalit bir xil qolishi shart — aks holda o'rnatilgan ilovani yangilab bo'lmaydi.
val signingFile = file(System.getenv("AKFA_SIGNING") ?: (System.getProperty("user.home") + "/.akfa-release.properties"))
val signing = Properties().apply { if (signingFile.exists()) signingFile.inputStream().use { load(it) } }

plugins {
    id("com.android.application")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

android {
    namespace = "uz.akfaerp.akfa_erp"
    compileSdk = flutter.compileSdkVersion
    ndkVersion = flutter.ndkVersion

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    defaultConfig {
        applicationId = "uz.akfaerp.akfa_erp"
        // You can update the following values to match your application needs.
        // For more information, see: https://flutter.dev/to/review-gradle-config.
        minSdk = flutter.minSdkVersion
        targetSdk = flutter.targetSdkVersion
        // Uses the version code from pubspec.yaml. When using split APKs, 1000 * ABI_VERSION
        // is added automatically by Flutter. (https://developer.android.com/studio/build/configure-apk-splits#configure-APK-versions)
        // You can force using the value of versionCode by specifying the `-P force-version-code-ignoring-abi=true`
        // flag during build.
        versionCode = flutter.versionCode
        // faqat haqiqiy telefonlar (arm, arm64): APK kichik, x86 qurilmada chala o'rnatilmaydi
        ndk { abiFilters += listOf("armeabi-v7a", "arm64-v8a") }
        versionName = flutter.versionName
    }

    signingConfigs {
        if (signing.getProperty("storeFile") != null) {
            create("release") {
                storeFile = file(signing.getProperty("storeFile"))
                storePassword = signing.getProperty("storePassword")
                keyAlias = signing.getProperty("keyAlias")
                keyPassword = signing.getProperty("keyPassword")
            }
        }
    }

    buildTypes {
        release {
            // kalit topilmasa — debug kalit (faqat sinov uchun; bunday APK'ni tarqatmang)
            signingConfig = signingConfigs.findByName("release") ?: signingConfigs.getByName("debug")
        }
    }
}

kotlin {
    compilerOptions {
        jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17
    }
}

flutter {
    source = "../.."
}
