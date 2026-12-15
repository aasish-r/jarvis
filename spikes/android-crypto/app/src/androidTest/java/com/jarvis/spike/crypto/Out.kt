package com.jarvis.spike.crypto

import androidx.test.platform.app.InstrumentationRegistry
import java.io.File

/** Writes test results where AGP pulls them (additionalTestOutputDir) before it uninstalls the APKs. Never keys. */
object Out {
    fun write(name: String, text: String) {
        val dir = InstrumentationRegistry.getArguments().getString("additionalTestOutputDir")
            ?: InstrumentationRegistry.getInstrumentation().targetContext.getExternalFilesDir(null)!!.path
        File(dir).mkdirs()
        File(dir, name).writeText(text)
    }
}
