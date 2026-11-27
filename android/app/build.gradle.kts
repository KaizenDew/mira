plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

android {
    namespace = "com.mira.assistant"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.mira.assistant"
        minSdk = 29 // Android 10: varsayılan asistan rolü
        targetSdk = 35
        // Vosk yerel kütüphanesi: yalnızca telefon işlemcileri (APK küçük kalsın)
        ndk { abiFilters += listOf("arm64-v8a", "armeabi-v7a") }
        versionCode = 4
        versionName = "1.2"
    }

    buildTypes {
        release {
            // Compose arayüzü yalnızca optimize derlemede akıcıdır; kişisel kullanım için hata ayıklama anahtarıyla imzalanır.
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            signingConfig = signingConfigs.getByName("debug")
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
}
