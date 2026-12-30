package io.github.madicen.themi

/** How long to wait before asking Themi again: 2 s, doubling, up to a minute. */
class Retries {
    private var next = FIRST

    fun wait(): Long = next.also { next = minOf(it * 2, LONGEST) }

    /** Themi answered, or the network came back: start again from the shortest. */
    fun reset() {
        next = FIRST
    }

    companion object {
        const val FIRST = 2_000L
        const val LONGEST = 60_000L
    }
}
