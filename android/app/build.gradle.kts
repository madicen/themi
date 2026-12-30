plugins {
    id("com.android.application")
}

// The version is Themi's own: a release passes -PthemiVersion=1.2.3. Anything else is a build
// to try out, older than every release.
val themiVersion = (findProperty("themiVersion") as String?) ?: "0.0.1"
val numbers = themiVersion.split(".").map { it.toInt() }
require(numbers.size == 3) { "themiVersion is three numbers, not $themiVersion" }

android {
    namespace = "io.github.madicen.themi"
    compileSdk = 36

    defaultConfig {
        applicationId = "io.github.madicen.themi"
        minSdk = 29 // Android 10: older wall frames too. Ours is on 14.
        targetSdk = 36
        versionName = themiVersion
        versionCode = numbers[0] * 1_000_000 + numbers[1] * 1_000 + numbers[2]
    }
    buildFeatures {
        buildConfig = true
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    lint {
        warningsAsErrors = true
        // New library and Android versions come out all the time: not a reason to fail a build.
        disable += setOf("GradleDependency", "NewerVersionAvailable", "AndroidGradlePluginVersion", "OldTargetApi")
    }
}

dependencies {
    implementation("androidx.activity:activity:1.13.1")
    implementation("androidx.core:core:1.17.0")
    implementation("androidx.webkit:webkit:1.15.0")
    testImplementation("junit:junit:4.13.2")
}
