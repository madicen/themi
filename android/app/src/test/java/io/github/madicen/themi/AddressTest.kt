package io.github.madicen.themi

import io.github.madicen.themi.Address.Problem
import io.github.madicen.themi.Address.Typed
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class AddressTest {
    private val themi = "https://themi.example.com"

    @Test
    fun anAddressIsReadHoweverItsTyped() {
        for (typed in listOf(
            "themi.example.com", " themi.example.com ", "https://themi.example.com",
            "HTTPS://Themi.Example.com/", "https://themi.example.com/wall/pair?x=1#top",
            "https://themi.example.com:443",
        )) {
            assertEquals(typed, Typed.Good(themi), Address.read(typed))
        }
        assertEquals(Typed.Good("$themi:8443"), Address.read("themi.example.com:8443/wall"))
    }

    @Test
    fun whatIsNotASecureAddressIsRefused() {
        assertEquals(Typed.Bad(Problem.EMPTY), Address.read("  "))
        assertEquals(Typed.Bad(Problem.NOT_HTTPS), Address.read("http://themi.example.com"))
        assertEquals(Typed.Bad(Problem.NOT_HTTPS), Address.read("ftp://themi.example.com"))
        for (typed in listOf("my themi", "https://", "https://me:pw@themi.example.com", "a.example:99999", "javascript:x")) {
            assertEquals(typed, Typed.Bad(Problem.UNREADABLE), Address.read(typed))
        }
    }

    @Test
    fun themisOwnPagesAreItsOwn() {
        for (url in listOf(themi, "$themi/wall", "$themi:443/wall?a=b", "https://THEMI.example.com/x", "$themi/a b|c")) {
            assertTrue(url, Address.isThemis(url, themi))
        }
    }

    @Test
    fun anyOtherSiteIsNot() {
        for (url in listOf(
            null, "", "about:blank", "http://themi.example.com/wall", "$themi:8443/wall",
            "https://themi.example.com.evil.example/", "https://evil.example/themi.example.com",
            "https://themi.example.com@evil.example/", "https://evil.example\\@themi.example.com/",
            "javascript:alert(1)", "intent://themi.example.com#Intent;scheme=https;end", "file:///etc/hosts",
        )) {
            assertFalse("$url", Address.isThemis(url, themi))
        }
    }
}
