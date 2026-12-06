allprojects {
    repositories {
        google()
        mavenCentral()
    }
}

val newBuildDir: Directory =
    rootProject.layout.buildDirectory
        .dir("../../build")
        .get()
rootProject.layout.buildDirectory.value(newBuildDir)

subprojects {
    val newSubprojectBuildDir: Directory = newBuildDir.dir(project.name)
    project.layout.buildDirectory.value(newSubprojectBuildDir)
}
subprojects {
    project.evaluationDependsOn(":app")
}

tasks.register<Delete>("clean") {
    delete(rootProject.layout.buildDirectory)
}

// Release yig'ishdagi lint tekshiruvi (lintVital*) o'chirilgan: lint JDK 21 funksiyasini (List.removeLast) chaqirib,
// bu kompyuterdagi JDK 18 da image_picker plaginini tahlil qilishda yiqiladi. Ilova kodi flutter analyze bilan tekshiriladi.
subprojects {
    tasks.matching { it.name.startsWith("lintVital") }.configureEach { enabled = false }
}
