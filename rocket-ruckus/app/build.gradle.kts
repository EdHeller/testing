plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "io.rocketruckus.game"
    compileSdk = 35

    defaultConfig {
        applicationId = "io.rocketruckus.game"
        minSdk = 24
        targetSdk = 35
        versionCode = 3
        versionName = "1.2"
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            // Signed with the local debug key so the APK can be sideloaded.
            // Replace with your own signing config before publishing to a store.
            signingConfig = signingConfigs.getByName("debug")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

kotlin {
    compilerOptions { jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17 }
}

dependencies {
    implementation("org.jbox2d:jbox2d-library:2.2.1.1")
    testImplementation("junit:junit:4.13.2")
}

tasks.withType<Test> {
    maxParallelForks = Runtime.getRuntime().availableProcessors().coerceAtMost(4)
    testLogging.showStandardStreams = true
}
