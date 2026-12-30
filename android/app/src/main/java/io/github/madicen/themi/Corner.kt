package io.github.madicen.themi

import kotlin.math.hypot

/**
 * Holding the top-left corner opens the app's menu. A tap or a drag that starts there is the
 * page's, as anywhere else. Sizes are in dp.
 */
class Corner(private val size: Float = 64f, private val slop: Float = 12f) {
    private var from: Pair<Float, Float>? = null

    /** A finger went down: true when it could be the start of a hold. */
    fun down(x: Float, y: Float): Boolean {
        from = if (x in 0f..size && y in 0f..size) x to y else null
        return from != null
    }

    /** The finger moved: false once it's gone too far to be a hold. */
    fun still(x: Float, y: Float): Boolean {
        val start = from ?: return false
        if (hypot(x - start.first, y - start.second) > slop) from = null
        return from != null
    }

    companion object {
        const val HOLD = 3_000L
    }
}
