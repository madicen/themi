package io.github.madicen.themi

/** Where a link leads when it isn't simply the next page of Themi's. */
object Links {
    private val SIGN_IN = Regex("^/(?:login|join)/[A-Za-z0-9_-]{6,100}$")
    private val OUTSIDE = setOf("http", "https", "mailto", "tel", "sms", "geo", "tg")

    /** The page of a sign-in link or invite typed where the address goes; null for any other. */
    fun signIn(typed: String): String? {
        val text = typed.trim()
        val path = text.substringAfter("://", text).let { it.substring(it.indexOf('/').coerceAtLeast(0)) }
        return path.takeWhile { it !in "?#" }.takeIf(SIGN_IN::matches)
    }

    /** `themi://login/…`, which the browser's page after Google's sign-in opens the app with. */
    fun fromBrowser(link: String?): String? =
        link?.takeIf { it.startsWith("themi://login/") }?.let { it.substring("themi:/".length) }
            ?.takeIf(SIGN_IN::matches)

    /**
     * `themi://connect/themi.example.com`, from "Connect this device" on Themi's `/app` page: the
     * address to fill in. Any web page can send one, so a person still presses Connect.
     */
    fun connect(link: String?): String? =
        link?.takeIf { it.startsWith("themi://connect/") }?.removePrefix("themi://connect/")
            ?.takeIf { rest -> rest.none { it in "/?#\\" } }
            ?.let { Address.originOf("https://$it") }

    /**
     * Whether another app may be asked to open it: another website, an email address, a phone
     * number. Never `intent:`, `file:` or `content:`, which could reach inside this one.
     */
    fun outside(url: String): Boolean = url.substringBefore(':', "").lowercase() in OUTSIDE
}
