import unittest

import app as application


class UIComparisonPageTests(unittest.TestCase):
    def setUp(self):
        self.client = application.app.test_client()

    def test_comparison_page_is_public_and_has_screenshot_placeholders(self):
        response = self.client.get("/ui-comparison")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"ORIGINAL UI", response.data)
        self.assertIn(b"AI SLOP UI", response.data)
        self.assertIn(b"static/images/ui-comparison/original/", response.data)
        self.assertIn(b"static/images/ui-comparison/ai-slop/", response.data)
        self.assertIn(b'href="/login"', response.data)
        self.assertIn(b"Return to Login", response.data)
        self.assertEqual(response.data.count(b'class="screenshot-pair"'), 8)
        self.assertEqual(response.data.count(b'class="description-section"'), 9)
        for pair_number in range(1, 9):
            pair_slug = f"{pair_number:02d}".encode()
            self.assertIn(
                b"/static/images/ui-comparison/original/pair-" + pair_slug + b".png",
                response.data,
            )
            self.assertIn(
                b"/static/images/ui-comparison/ai-slop/pair-" + pair_slug + b".png",
                response.data,
            )

    def test_login_page_links_to_comparison_page(self):
        response = self.client.get("/login")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'<a href="/ui-comparison">UI BEFORE AND AFTER</a>', response.data)


if __name__ == "__main__":
    unittest.main()
