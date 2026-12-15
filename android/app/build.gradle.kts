plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

android {
    namespace = "com.example.witnessworld"
    compileSdk = 35

    defaultConfig {
        applicationId = "world.witness.trion"
        minSdk = 24
        targetSdk = 35
        versionCode = 1
        versionName = "1.0"
        val apiBaseUrl = project.findProperty("WITNESS_WORLD_API_BASE_URL")?.toString() ?: "http://10.0.2.2:8000/"
        buildConfigField("String", "API_BASE_URL", "\"$apiBaseUrl\"")
    }

    signingConfigs {
        if (project.hasProperty("WITNESS_WORLD_KEYSTORE")) {
            create("release") {
                storeFile = file(project.property("WITNESS_WORLD_KEYSTORE") as String)
                storePassword = project.findProperty("WITNESS_WORLD_STORE_PASSWORD")?.toString()
                keyAlias = project.findProperty("WITNESS_WORLD_KEY_ALIAS")?.toString()
                keyPassword = project.findProperty("WITNESS_WORLD_KEY_PASSWORD")?.toString()
            }
        }
    }

    buildTypes {
        release {
            if (project.hasProperty("WITNESS_WORLD_KEYSTORE")) {
                signingConfig = signingConfigs.getByName("release")
            }
        }
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }
}

dependencies {
    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.compose.ui)
    implementation(libs.androidx.compose.material3)
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.core.ktx)
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
}
