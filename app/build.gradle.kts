plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}
android {
    namespace = "com.example.recorder"
    compileSdk = 35
    defaultConfig {
        applicationId = "com.example.recorder"
        minSdk = 29
        targetSdk = 34
        // номер сборки приходит из GitHub Actions (-PbuildNumber=...), по нему приложение понимает, что вышла новая версия
        val build = (project.findProperty("buildNumber") as String?)?.toIntOrNull() ?: 1
        versionCode = build
        versionName = "2.$build"
        // сборка ffmpeg для Android существует только для 64-битных телефонов (почти все современные)
        ndk { abiFilters += listOf("arm64-v8a") }
    }
    signingConfigs {
        // постоянный ключ: благодаря ему новая версия устанавливается поверх старой
        create("release") {
            storeFile = file("release.keystore")
            storePassword = "audiovideo"
            keyAlias = "audiovideo"
            keyPassword = "audiovideo"
        }
    }
    buildTypes {
        getByName("release") {
            signingConfig = signingConfigs.getByName("release")
            isMinifyEnabled = false
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}
dependencies {
    implementation("androidx.documentfile:documentfile:1.0.1")
    implementation("androidx.annotation:annotation:1.7.1")
    implementation("androidx.core:core:1.13.1")
    // Полная сборка ffmpeg (с H.264/H.265/MP3): положите файл app/libs/ffmpeg-kit-release.aar — он подхватится сам.
    // Без него используется бесплатная сборка из Maven Central (VP8/VP9/AV1, AAC, FLAC, Opus, Vorbis и др.).
    if (file("libs/ffmpeg-kit-release.aar").exists()) {
        implementation(mapOf("name" to "ffmpeg-kit-release", "ext" to "aar"))
        implementation("com.arthenica:smart-exception-java:0.2.1")
    } else {
        implementation("dev.ffmpegkit-maintained:ffmpeg:8.1.7")
    }
}
