plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.chaquo.python")
}

android {
    namespace = "com.a1m.glorybot"
    compileSdk = 34

    defaultConfig {
        applicationId = "com.a1m.glorybot"
        minSdk = 24
        targetSdk = 34
        versionCode = 1
        versionName = "2.0"

        ndk {
            abiFilters += listOf("arm64-v8a", "armeabi-v7a")
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }
}

chaquopy {
    defaultConfig {
        version = "3.11"
        buildPython("python3")
        pip {
            install("requests==2.31.0")
            install("urllib3==2.0.7")
            install("httpx==0.25.2")
            install("aiohttp==3.8.6")
            install("pycryptodome==3.19.0")
            install("protobuf==3.20.3")
            install("protobuf-decoder==0.4.0")
            install("colorama==0.4.6")
            install("google-play-scraper==1.2.4")
        }
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("com.google.android.material:material:1.12.0")
    implementation("androidx.constraintlayout:constraintlayout:2.1.4")
}
