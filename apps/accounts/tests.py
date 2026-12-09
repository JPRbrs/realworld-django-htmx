from articles.models import Article
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

User = get_user_model()


class AccountTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.password = "example-test-password"
        cls.user = User.objects.create_user("reader@example.com", cls.password, username="reader")

    def test_registration_creates_user_and_starts_session(self):
        response = self.client.post(
            reverse("register"),
            {"username": "writer", "email": "writer@example.com", "password": self.password},
        )

        self.assertRedirects(response, reverse("home"), fetch_redirect_response=False)
        user = User.objects.get(email="writer@example.com")
        self.assertEqual(user.username, "writer")
        self.assertTrue(user.check_password(self.password))
        self.assertEqual(self.client.session["_auth_user_id"], str(user.pk))

    def test_registration_reports_duplicate_email_and_username_on_their_fields(self):
        for field, username, email in (
            ("email", "writer", self.user.email),
            ("username", self.user.username, "writer@example.com"),
        ):
            with self.subTest(field=field):
                response = self.client.post(
                    reverse("register"), {"username": username, "email": email, "password": self.password}
                )

                self.assertEqual(response.status_code, 200)
                self.assertFormError(response.context["form"], field, f"This {field} has already been taken.")
                self.assertEqual(User.objects.count(), 1)
                self.assertNotIn("_auth_user_id", self.client.session)

    def test_registration_rejects_an_invalid_email(self):
        response = self.client.post(
            reverse("register"), {"username": "writer", "email": "invalid", "password": self.password}
        )

        self.assertFormError(response.context["form"], "email", "Enter a valid email address.")
        self.assertFalse(User.objects.filter(username="writer").exists())

    def test_login_by_email_and_post_logout(self):
        response = self.client.post(reverse("login"), {"email": self.user.email, "password": self.password})

        self.assertRedirects(response, reverse("home"), fetch_redirect_response=False)
        self.assertEqual(self.client.session["_auth_user_id"], str(self.user.pk))
        logout_url = reverse("logout")
        self.assertEqual(self.client.get(logout_url).status_code, 405)
        self.assertIn("_auth_user_id", self.client.session)
        self.assertRedirects(self.client.post(logout_url), reverse("home"), fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_rejects_an_incorrect_password(self):
        response = self.client.post(reverse("login"), {"email": self.user.email, "password": "incorrect"})

        self.assertFormError(response.context["form"], None, "Invalid email or password.")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_settings_requires_login(self):
        url = reverse("settings")
        self.assertRedirects(self.client.get(url), f"{reverse('login')}?next={url}", fetch_redirect_response=False)

    def test_settings_updates_profile_and_preserves_password_when_blank(self):
        self.client.force_login(self.user)
        image = "https://example.com/avatar.png"
        response = self.client.post(
            reverse("settings"),
            {"username": "updated", "email": "updated@example.com", "bio": "A new bio", "image": image},
        )

        self.assertRedirects(response, reverse("profile", args=["updated"]))
        self.user.refresh_from_db()
        self.assertEqual(self.user.username, "updated")
        self.assertEqual(self.user.email, "updated@example.com")
        self.assertEqual(self.user.bio, "A new bio")
        self.assertEqual(self.user.image, image)
        self.assertTrue(self.user.check_password(self.password))

    def test_settings_changes_password_and_keeps_user_signed_in(self):
        self.client.force_login(self.user)
        new_password = "new-example-password"
        response = self.client.post(
            reverse("settings"), {"username": self.user.username, "email": self.user.email, "password": new_password}
        )

        self.assertRedirects(response, reverse("profile", args=[self.user.username]))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(new_password))
        self.assertEqual(self.client.get(reverse("settings")).status_code, 200)


class ProfileTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.reader = User.objects.create_user("reader@example.com", username="reader")
        cls.writer = User.objects.create_user("writer@example.com", username="writer")
        cls.written = Article.objects.create(author=cls.writer, title="Written by the writer")
        cls.favorited = Article.objects.create(author=cls.reader, title="Favorited by the writer")
        cls.favorited.favorites.add(cls.writer, cls.reader)

    def test_profile_tabs_show_authored_and_favorited_articles(self):
        self.client.force_login(self.reader)
        authored = self.client.get(reverse("profile", args=[self.writer.username]))
        favorites = self.client.get(reverse("profile_favorites", args=[self.writer.username]))

        self.assertEqual(authored.context["articles"], [self.written])
        self.assertEqual(favorites.context["articles"], [self.favorited])
        self.assertEqual(favorites.context["articles"][0].num_favorites, 2)

    def test_missing_profile_uses_profile_not_found_template(self):
        response = self.client.get(reverse("profile", args=["missing"]))

        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, "accounts/profile_404.html")

    def test_htmx_follow_and_unfollow_updates_button_and_profile(self):
        self.client.force_login(self.reader)
        follow_url = reverse("follow", args=[self.writer.username])
        profile_url = reverse("profile", args=[self.writer.username])

        followed = self.client.post(follow_url, headers={"HX-Request": "true"})
        self.assertTemplateUsed(followed, "partials/follow_button.html")
        self.assertContains(followed, f"Unfollow {self.writer.username}")
        self.assertTrue(self.client.get(profile_url).context["is_following"])

        unfollowed = self.client.post(follow_url, headers={"HX-Request": "true"})
        self.assertContains(unfollowed, f"Follow {self.writer.username}")
        self.assertFalse(self.client.get(profile_url).context["is_following"])

    def test_user_cannot_follow_their_own_profile(self):
        self.client.force_login(self.reader)
        response = self.client.post(reverse("follow", args=[self.reader.username]))

        self.assertRedirects(response, reverse("profile", args=[self.reader.username]))
        self.assertFalse(self.reader.is_following(self.reader))
