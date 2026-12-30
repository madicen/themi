package io.github.madicen.themi

/** Themi's address: an https origin, like `https://themi.example.com`, and nothing after it. */
object Address {
    enum class Problem { EMPTY, NOT_HTTPS, UNREADABLE }

    sealed interface Typed {
        data class Good(val origin: String) : Typed

        data class Bad(val problem: Problem) : Typed
    }

    /** What someone typed, as an origin. A missing `https://` is added; a path is dropped. */
    fun read(typed: String): Typed {
        val text = typed.trim()
        if (text.isEmpty()) return Typed.Bad(Problem.EMPTY)
        val scheme = Regex("^([A-Za-z][A-Za-z0-9+.-]*)://").find(text)?.groupValues?.get(1)
        if (scheme != null && !scheme.equals("https", ignoreCase = true)) {
            return Typed.Bad(Problem.NOT_HTTPS)
        }
        val origin = originOf(if (scheme == null) "https://$text" else text)
        return if (origin == null) Typed.Bad(Problem.UNREADABLE) else Typed.Good(origin)
    }

    /**
     * The origin of an https link, or null for anything else: another scheme, a name and
     * password in it, or a host that can't be one. A backslash ends the host, as it does in a
     * browser, so `https://evil.example\@themi.example` is evil.example's.
     */
    fun originOf(url: String): String? {
        if (!url.startsWith("https://", ignoreCase = true)) return null
        val host = url.substring("https://".length).takeWhile { it !in "/?#\\" }.lowercase()
        val parts = HOST.matchEntire(host) ?: return null
        val port = parts.groupValues[2]
        if (port.isEmpty() || port.toInt() == 443) return "https://${parts.groupValues[1]}"
        return if (port.toInt() in 1..65535) "https://${parts.groupValues[1]}:${port.toInt()}" else null
    }

    fun isThemis(url: String?, origin: String): Boolean = url != null && originOf(url) == origin

    private val HOST = Regex("([a-z0-9](?:[a-z0-9.-]*[a-z0-9])?)(?::(\\d{1,5}))?")
}
