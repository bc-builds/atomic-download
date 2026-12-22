import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// La clave de firma no va en el repo: se lee de android/firma.properties si existe.
val firma = rootProject.file("firma.properties").takeIf { it.exists() }
    ?.let { f -> Properties().apply { f.inputStream().use(::load) } }

android {
    namespace = "app.atomicdownload"
    compileSdk = 35

    defaultConfig {
        applicationId = "app.atomicdownload"
        minSdk = 29
        targetSdk = 34
        // GitHub Actions pone su número: 1.7.1, 1.7.2… Las compiladas a mano son 1.7
        val compilacion = (findProperty("compilacion") as String?)?.toInt()
        versionCode = if (compilacion != null) 1000 + compilacion else 8
        versionName = "1.7" + (compilacion?.let { ".$it" } ?: "")
        buildConfigField("String", "REPOSITORIO", "\"${findProperty("repositorio") ?: ""}\"")
    }
    // La interfaz es la misma que la del ordenador
    sourceSets["main"].assets.srcDirs("../../static", "../../complementos")

    buildFeatures.buildConfig = true

    splits.abi {
        isEnable = true
        reset()
        include("arm64-v8a", "armeabi-v7a")
        isUniversalApk = false
    }
    // Python y ffmpeg son ejecutables: tienen que quedar extraídos en disco
    packaging.jniLibs.useLegacyPackaging = true

    if (firma != null) signingConfigs.create("propia") {
        storeFile = rootProject.file(firma.getProperty("archivo"))
        storePassword = firma.getProperty("clave")
        keyAlias = firma.getProperty("alias")
        keyPassword = firma.getProperty("clave")
    }
    buildTypes.getByName("release") {
        isMinifyEnabled = false
        signingConfig = signingConfigs.findByName("propia") ?: signingConfigs.getByName("debug")
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions.jvmTarget = "17"
}

dependencies {
    val ytdl = "0.18.1"
    implementation("io.github.junkfood02.youtubedl-android:library:$ytdl")
    implementation("io.github.junkfood02.youtubedl-android:ffmpeg:$ytdl")
}
