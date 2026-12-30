package io.github.madicen.themi

/** What the app is on, chosen with the address: the household's wall, or one person's own device. */
enum class Kind(val agent: String, val start: String) {
    /** Full screen, always lit, and only ever the wall. */
    WALL("ThemiApp", "/wall"),

    /** The website, as an app among others. Themi doesn't take it for a frame (`ThemiPhone`). */
    PHONE("ThemiPhone", "/"),
    ;

    companion object {
        /** An app paired before there was a choice is on a wall. */
        fun kept(name: String?, paired: Boolean): Kind? =
            entries.firstOrNull { it.name == name } ?: if (paired) WALL else null

        /** The choice to start from, by the screen's shorter side in dp. A person can change it. */
        fun guess(shortSide: Int): Kind = if (shortSide < 600) PHONE else WALL
    }
}
