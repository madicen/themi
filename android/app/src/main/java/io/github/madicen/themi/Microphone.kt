package io.github.madicen.themi

/** The microphone is given to Themi's own pages, for sound and nothing else. */
object Microphone {
    const val AUDIO = "android.webkit.resource.AUDIO_CAPTURE" // PermissionRequest's

    fun allowed(asking: String?, origin: String, wants: Array<String>): Boolean =
        Address.isThemis(asking, origin) && wants.contentEquals(arrayOf(AUDIO))
}
