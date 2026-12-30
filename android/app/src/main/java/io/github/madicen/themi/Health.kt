package io.github.madicen.themi

import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import javax.net.ssl.SSLException

/** Is it Themi at this address? Asks its `/health`, which says so with no sign-in. */
object Health {
    enum class Answer { THEMI, NOT_THEMI, UNTRUSTED, UNREACHABLE }

    /** Waits on the network: never call it on the main thread. */
    fun ask(origin: String): Answer {
        val connection = URL("$origin/health").openConnection() as HttpURLConnection
        return try {
            connection.connectTimeout = 10_000
            connection.readTimeout = 10_000
            connection.instanceFollowRedirects = false
            val status = connection.responseCode
            val body = (if (status < 400) connection.inputStream else connection.errorStream)
                ?.use { it.readNBytesUpTo(4_096) }.orEmpty()
            if (isThemi(status, body)) Answer.THEMI else Answer.NOT_THEMI
        } catch (_: SSLException) {
            Answer.UNTRUSTED
        } catch (_: IOException) {
            Answer.UNREACHABLE
        } finally {
            connection.disconnect()
        }
    }

    /** 503 is Themi too: running, with something wrong it's telling its owner about. */
    fun isThemi(status: Int, body: String): Boolean =
        (status == 200 || status == 503) && "\"telegram_poller\"" in body && "\"schema\"" in body

    private fun java.io.InputStream.readNBytesUpTo(most: Int): String {
        val bytes = ByteArray(most)
        var got = 0
        while (got < most) {
            val read = read(bytes, got, most - got)
            if (read < 0) break
            got += read
        }
        return String(bytes, 0, got, Charsets.UTF_8)
    }
}
