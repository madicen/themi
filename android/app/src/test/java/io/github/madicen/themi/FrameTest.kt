package io.github.madicen.themi

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class FrameTest {
    private val themi = "https://themi.example.com"

    @Test
    fun theWaitsGrowToAMinuteAndStartAgain() {
        val retries = Retries()
        assertEquals(listOf(2L, 4L, 8L, 16L, 32L, 60L, 60L), List(7) { retries.wait() / 1_000 })
        retries.reset()
        assertEquals(2_000L, retries.wait())
    }

    @Test
    fun onlyThemiGetsTheMicrophoneAndOnlyForSound() {
        val video = "android.webkit.resource.VIDEO_CAPTURE"
        assertTrue(Microphone.allowed("$themi/", themi, arrayOf(Microphone.AUDIO)))
        assertFalse(Microphone.allowed("https://evil.example/", themi, arrayOf(Microphone.AUDIO)))
        assertFalse(Microphone.allowed("$themi/", themi, arrayOf(video)))
        assertFalse(Microphone.allowed("$themi/", themi, arrayOf(Microphone.AUDIO, video)))
        assertFalse(Microphone.allowed(null, themi, arrayOf(Microphone.AUDIO)))
        assertFalse(Microphone.allowed("$themi/", themi, arrayOf()))
    }

    @Test
    fun theWallSaysHowDimTheNightIs() {
        assertEquals(0.3f, Night.brightness("night 30"))
        assertEquals(0.01f, Night.brightness("night 1"))
        assertEquals(Night.DAY, Night.brightness("day"))
        for (other in listOf(null, "", "night", "night 0", "night 100", "night 30 ", "dusk")) {
            assertEquals(null, Night.brightness(other))
        }
    }

    @Test
    fun themiIsKnownByItsHealthPage() {
        val body = """{"status":"ok","database":"ok","schema":"current","telegram_poller":"alive"}"""
        assertTrue(Health.isThemi(200, body))
        assertTrue(Health.isThemi(503, body))
        assertFalse(Health.isThemi(200, """{"status":"ok"}"""))
        assertFalse(Health.isThemi(302, body))
    }

    @Test
    fun onlyANewerAppIsAnUpdate() {
        assertEquals("1.24.0", Versions.latest("""{"version":"1.24.0"}"""))
        assertEquals(null, Versions.latest("""{"version":"latest"}"""))
        assertEquals(null, Versions.latest("<html>"))
        assertTrue(Versions.newer("1.10.0", "1.9.9"))
        assertTrue(Versions.newer("2.0.0", "1.99.99"))
        assertFalse(Versions.newer("1.9.9", "1.10.0"))
        assertFalse(Versions.newer("1.2.3", "1.2.3"))
    }

    @Test
    fun aHoldInTheCornerIsNotATapElsewhereOrADrag() {
        val corner = Corner()
        assertFalse(corner.down(200f, 10f))
        assertFalse(corner.still(200f, 10f))
        assertTrue(corner.down(20f, 20f))
        assertTrue(corner.still(24f, 22f))
        assertFalse(corner.still(60f, 20f))
        assertFalse("coming back doesn't start it again", corner.still(20f, 20f))
    }
}
