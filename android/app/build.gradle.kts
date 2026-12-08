plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

val signingFile = rootProject.file("signing/mira.keystore")
// GitHub'da yayınlanan APK'lar için ayrı, şifreli yayın anahtarı. Yalnızca `build.ps1 -Release`
// şifreyi ortam değişkeniyle verdiğinde kullanılır; şifre hiçbir dosyaya yazılmaz.
val releaseKeyFile = System.getenv("MIRA_RELEASE_KEYSTORE")?.takeIf { it.isNotBlank() }?.let(::file)
    ?: rootProject.file("signing/release.keystore")
val releasePassword = System.getenv("MIRA_RELEASE_PASSWORD").orEmpty()
val useReleaseKey = releasePassword.isNotEmpty()
if (useReleaseKey && !releaseKeyFile.exists()) {
    throw GradleException("Yayın anahtarı bulunamadı: $releaseKeyFile")
}
val buildCode = ((System.currentTimeMillis() - 1_767_225_600_000L) / 60_000L).toInt().coerceAtLeast(10)

android {
    namespace = "com.mira.assistant"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.mira.assistant"
        minSdk = 29 // Android 10: varsayılan asistan rolü
        targetSdk = 35
        // Vosk yerel kütüphanesi: yalnızca telefon işlemcileri (APK küçük kalsın)
        ndk { abiFilters += listOf("arm64-v8a", "armeabi-v7a") }
        // Her derleme bir öncekinden büyük sürüm kodu alır (2026 başından beri geçen dakika):
        // telefon her yeni APK'yı silmeden, verileri koruyarak üzerine kurar.
        versionCode = buildCode
        versionName = "0.9.0-beta"
        buildConfigField("long", "BUILD_TIME", "${System.currentTimeMillis()}L")
    }

    signingConfigs {
        // Sabit imza: anahtar değişirse Android güncellemeyi reddeder, uygulamayı silmek gerekir.
        // build.ps1 ilk derlemede bilgisayarın hata ayıklama anahtarını android/signing/ altına kopyalar.
        create("mira") {
            storeFile = signingFile
            storePassword = "android"
            keyAlias = "androiddebugkey"
            keyPassword = "android"
        }
        if (useReleaseKey) {
            create("githubRelease") {
                storeFile = releaseKeyFile
                storePassword = releasePassword
                keyAlias = "mira"
                keyPassword = releasePassword
            }
        }
    }

    buildTypes {
        release {
            // Compose arayüzü yalnızca optimize derlemede akıcıdır; kişisel kullanım için sabit Mira anahtarıyla imzalanır.
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            signingConfig = when {
                useReleaseKey -> signingConfigs.getByName("githubRelease")
                signingFile.exists() -> signingConfigs.getByName("mira")
                else -> signingConfigs.getByName("debug")
            }
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
}

dependencies {
    implementation(platform("androidx.compose:compose-bom:2024.12.01"))
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-extended")
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.7")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("androidx.media3:media3-exoplayer:1.5.0")
    implementation("com.journeyapps:zxing-android-embedded:4.3.0")
    // "Hey Mira": çevrimdışı konuşma tanıma (yalnızca uyandırma kelimesi)
    implementation("com.alphacephei:vosk-android:0.3.47@aar")
    implementation("net.java.dev.jna:jna:5.13.0@aar")

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20240303") // JSONObject, cihaz olmadan testlerde
}
