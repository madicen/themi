package io.github.madicen.themi

/** What the wall says about the night, as this window's brightness. */
object Night {
    /** The frame's own brightness, whatever it's set to. */
    const val DAY = -1f

    private val NIGHT = Regex("night ([1-9][0-9]?)")

    /** For "day", or "night 30" (of 100); null for anything else. */
    fun brightness(said: String?): Float? {
        if (said == "day") return DAY
        val level = NIGHT.matchEntire(said.orEmpty()) ?: return null
        return level.groupValues[1].toInt() / 100f
    }
}
