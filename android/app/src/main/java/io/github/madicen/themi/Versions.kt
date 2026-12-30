package io.github.madicen.themi

/** Themi's `/app/latest.json`: the version of the app it has, and whether that's a newer one. */
object Versions {
    private val LATEST = Regex("\"version\"\\s*:\\s*\"(\\d{1,3})\\.(\\d{1,3})\\.(\\d{1,3})\"")

    fun latest(json: String): String? = LATEST.find(json)?.run { groupValues.drop(1).joinToString(".") }

    fun newer(there: String, here: String): Boolean {
        val (theirs, ours) = listOf(there, here).map { it.split(".").map(String::toInt) }
        for ((a, b) in theirs.zip(ours)) if (a != b) return a > b
        return false
    }
}
