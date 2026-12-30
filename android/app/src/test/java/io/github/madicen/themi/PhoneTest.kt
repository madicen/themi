package io.github.madicen.themi

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PhoneTest {
    private val token = "aB3_-xYz09aB3_-xYz09"

    @Test
    fun aWallOpensTheWallAndAPhoneTheWebsite() {
        assertEquals("/wall", Kind.WALL.start)
        assertEquals("/", Kind.PHONE.start)
        assertEquals("a phone isn't taken for a frame", "ThemiPhone", Kind.PHONE.agent)
    }

    @Test
    fun theChoiceIsKeptAndAnAppFromBeforeItIsOnAWall() {
        assertEquals(Kind.PHONE, Kind.kept("PHONE", paired = true))
        assertEquals(Kind.WALL, Kind.kept(null, paired = true))
        assertEquals(null, Kind.kept(null, paired = false))
        assertEquals(Kind.PHONE, Kind.guess(411))
        assertEquals(Kind.WALL, Kind.guess(800))
    }

    @Test
    fun aSignInLinkCanBePastedAsTheAddress() {
        for (typed in listOf(
            "https://themi.example.com/login/$token", " themi.example.com/login/$token ",
            "https://themi.example.com/login/$token?x=1#y",
        )) {
            assertEquals(typed, "/login/$token", Links.signIn(typed))
        }
        assertEquals("/join/$token", Links.signIn("https://themi.example.com/join/$token"))
        for (typed in listOf(
            "", "themi.example.com", "https://themi.example.com/", "https://themi.example.com/login/",
            "https://themi.example.com/login/$token/x", "https://themi.example.com/wall/login/$token",
        )) {
            assertEquals(typed, null, Links.signIn(typed))
        }
    }

    @Test
    fun onlyASignInComesBackFromTheBrowser() {
        assertEquals("/login/$token", Links.fromBrowser("themi://login/$token"))
        for (link in listOf(
            null, "", "themi://login/", "themi://login/../settings", "themi://login/$token/../../x",
            "themi://login/$token?next=x", "themi://join/$token", "https://evil.example/login/$token",
        )) {
            assertEquals("$link", null, Links.fromBrowser(link))
        }
    }

    @Test
    fun theAppPageFillsInOnlyAnAddress() {
        assertEquals("https://themi.example.com", Links.connect("themi://connect/themi.example.com"))
        assertEquals("https://themi.example.com:8443", Links.connect("themi://connect/themi.example.com:8443"))
        for (link in listOf(
            null, "", "themi://connect/", "themi://connect/a.example/wall", "themi://connect/me@a.example",
            "themi://connect/a.example?x", "themi://connect/http://a.example", "themi://login/themi.example.com",
            "https://connect/themi.example.com",
        )) {
            assertEquals("$link", null, Links.connect(link))
        }
    }

    @Test
    fun otherSitesOpenOutsideAndNothingReachesInside() {
        for (url in listOf("https://example.com/a", "HTTP://example.com", "mailto:a@example.com", "tel:123")) {
            assertTrue(url, Links.outside(url))
        }
        for (url in listOf(
            "intent://x#Intent;component=a/b;end", "file:///data/data/x", "content://x/y",
            "javascript:alert(1)", "themi://login/$token", "market://details", "nothing", "",
        )) {
            assertFalse(url, Links.outside(url))
        }
    }
}
