import unittest

import app as application


class ArchitectureLayoutTests(unittest.TestCase):
    def setUp(self):
        self.client = application.app.test_client()
        with self.client.session_transaction() as session:
            session["user_id"] = 1
            session["user_name"] = "Architecture Test"

    def test_architecture_page_renders_horizontal_layers_and_verified_components(self):
        response = self.client.get("/architecture")

        self.assertEqual(response.status_code, 200)
        for item in (
            b"architecture-layer",
            b"layer-label",
            b"layer-components",
            b"layer-connector",
            b"Render Web Service",
            b"budgetanalyzer-mg9i.onrender.com",
            b"SQLite database file",
            b"Frankfurter Currency API",
            b"Bearer Token REST API",
            b"run_batch_clean()",
            b"PostgreSQL migration is not represented as complete",
        ):
            self.assertIn(item, response.data)

    def test_architecture_styles_are_scoped_dark_and_responsive(self):
        with open("static/style.css", encoding="utf-8") as stylesheet:
            css = stylesheet.read()

        self.assertIn(".architecture-page { max-width: 1500px; color: #e8edf6; background: #101722;", css)
        self.assertIn(".architecture-layer { display:grid; grid-template-columns:", css)
        self.assertIn("@media (max-width:700px)", css)


if __name__ == "__main__":
    unittest.main()
