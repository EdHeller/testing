import java.util.zip.ZipFile
import javax.xml.parsers.DocumentBuilderFactory
import org.objectweb.asm.ClassReader
import org.objectweb.asm.ClassVisitor
import org.objectweb.asm.ClassWriter
import org.objectweb.asm.MethodVisitor
import org.objectweb.asm.Opcodes

buildscript {
    repositories { mavenCentral() }
    dependencies { classpath("org.ow2.asm:asm:9.8") }
}

plugins {
    id("org.jetbrains.kotlin.jvm") version "2.2.21"
    id("org.teavm") version "0.13.1"
}

val android = file("../../app/src/main")

/** Android makes the R class from strings.xml. This does the same, and adds the texts. */
val strings by tasks.registering {
    val xml = android.resolve("res/values/strings.xml")
    val out = layout.buildDirectory.dir("generated/strings")
    inputs.file(xml)
    outputs.dir(out)
    doLast {
        val nodes = DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(xml).getElementsByTagName("string")
        val all = (0 until nodes.length).map { nodes.item(it) }.map { it.attributes.getNamedItem("name").nodeValue to it.textContent }
        val dir = out.get().file("io/rocketruckus/game").asFile.apply { mkdirs() }
        dir.resolve("R.kt").writeText(buildString {
            append("package io.rocketruckus.game\n\nobject R {\n    object string {\n")
            all.forEachIndexed { i, (name, _) -> append("        const val $name = ${i + 1}\n") }
            append("        val texts = arrayOf(\"\",\n")
            for ((_, text) in all) append("            \"${text.replace("\"", "\\\"").replace("$", "\\$")}\",\n")
            append("        )\n    }\n}\n")
        })
    }
}

kotlin {
    jvmToolchain(21)
    sourceSets.main {
        kotlin.srcDir(android.resolve("java"))
        kotlin.srcDir(strings)
        // These have their own versions here.
        for (own in listOf("Edges", "OneAtATime", "Sound", "StageBuilder")) kotlin.exclude("io/rocketruckus/game/$own.kt")
    }
}

dependencies {
    implementation("org.jbox2d:jbox2d-library:2.2.1.1")
    implementation(teavm.libs.jso)
    implementation(teavm.libs.jsoApis)
}

/**
 * JavaScript calculates in 64 bits, Android in 32. Falling towers magnify the difference until levels play out
 * differently, so this adds the missing rounding after every float operation in the game and the physics library.
 */
val single by tasks.registering {
    val classes = sourceSets.main.map { it.output.classesDirs }
    val libraries = configurations.runtimeClasspath
    val out = layout.buildDirectory.dir("single")
    inputs.files(classes, libraries)
    outputs.dir(out)
    doLast {
        val dir = out.get().asFile.apply { deleteRecursively(); mkdirs() }
        fun convert(name: String, bytes: ByteArray) {
            val writer = ClassWriter(ClassWriter.COMPUTE_MAXS)
            ClassReader(bytes).accept(object : ClassVisitor(Opcodes.ASM9, writer) {
                override fun visitMethod(access: Int, n: String, d: String, s: String?, e: Array<String>?) =
                    object : MethodVisitor(Opcodes.ASM9, super.visitMethod(access, n, d, s, e)) {
                        override fun visitInsn(op: Int) {
                            super.visitInsn(op)
                            if (op in setOf(Opcodes.FADD, Opcodes.FSUB, Opcodes.FMUL, Opcodes.FDIV, Opcodes.FREM, Opcodes.I2F, Opcodes.L2F, Opcodes.D2F))
                                visitMethodInsn(Opcodes.INVOKESTATIC, "io/rocketruckus/game/Single", "of", "(F)F", false)
                        }
                        // Processors disagree about the last digit of these; see Exact.java.
                        override fun visitMethodInsn(op: Int, owner: String, name: String, d: String, itf: Boolean) {
                            val swap = owner in setOf("java/lang/Math", "java/lang/StrictMath") && name in setOf("sin", "cos", "atan2", "hypot")
                            super.visitMethodInsn(op, if (swap) "io/rocketruckus/game/Exact" else owner, name, d, itf)
                        }
                        // 0.1f must not turn into the 64-bit 0.1.
                        override fun visitLdcInsn(value: Any) {
                            if (value is Float) { super.visitLdcInsn(value.toDouble()); super.visitInsn(Opcodes.D2F) } else super.visitLdcInsn(value)
                        }
                    }
            }, 0)
            dir.resolve(name).apply { parentFile.mkdirs() }.writeBytes(writer.toByteArray())
        }
        for (root in classes.get()) root.walk().filter { it.extension == "class" }.forEach {
            val name = it.relativeTo(root).path
            if (name.endsWith("/Single.class")) dir.resolve(name).apply { parentFile.mkdirs() }.writeBytes(it.readBytes()) else convert(name, it.readBytes())
        }
        ZipFile(libraries.get().single { "jbox2d" in it.name }).use { zip ->
            for (e in zip.entries()) if (e.name.endsWith(".class")) convert(e.name, zip.getInputStream(e).readBytes())
        }
    }
}

afterEvaluate { tasks.generateJavaScript {
    val original = classpath.from.toList()
    classpath.setFrom(single, original) // the first copy of a class wins
} }

teavm {
    js {
        addedToWebApp = false
        mainClass = "io.rocketruckus.game.MainKt"
        targetFileName = "engine.js"
    }
}

/** One self-contained page, which the iPhone app carries inside. */
val page by tasks.registering {
    val script = tasks.generateJavaScript
    val template = file("page/index.html")
    val out = file("../RocketRuckus/game.html")
    inputs.files(script, template)
    outputs.file(out)
    doLast {
        val js = script.get().outputs.files.asFileTree.single { it.name == "engine.js" }.readText()
        check("</script" !in js)
        out.parentFile.mkdirs()
        out.writeText(template.readText().replace("/*ENGINE*/", js))
    }
}
