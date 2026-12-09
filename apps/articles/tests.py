from io import StringIO

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from articles.models import Article

User = get_user_model()


class ArticleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.author = User.objects.create_user("writer@example.com", username="writer")
        cls.reader = User.objects.create_user("reader@example.com", username="reader")
        cls.article = Article.objects.create(author=cls.author, title="Original title", content="**Bold text**")
        cls.article.tags.add("original")

    def test_create_requires_login(self):
        url = reverse("article_create")
        self.assertRedirects(
            self.client.post(url, {"title": "Anonymous draft"}),
            f"{reverse('login')}?next={url}",
            fetch_redirect_response=False,
        )
        self.assertFalse(Article.objects.filter(title="Anonymous draft").exists())

    def test_create_persists_article_fields_and_refreshes_cached_tags(self):
        self.client.force_login(self.author)
        cache.delete("all_tags")
        self.addCleanup(cache.delete, "all_tags")
        home_url = reverse("home")
        self.assertNotContains(self.client.get(home_url), "tutorial")

        response = self.client.post(
            reverse("article_create"),
            {
                "title": "My Django Draft",
                "description": "A summary",
                "body": "Writing **Markdown**",
                "tags": "tutorial, django, , tutorial",
            },
        )

        self.assertRedirects(response, reverse("article_detail", args=["my-django-draft"]))
        article = Article.objects.get(slug="my-django-draft")
        self.assertEqual(article.author, self.author)
        self.assertEqual(article.summary, "A summary")
        self.assertEqual(article.content, "Writing **Markdown**")
        self.assertCountEqual(article.tags.names(), ["tutorial", "django"])
        self.assertContains(self.client.get(home_url), "tutorial")

    def test_create_renders_validation_error_for_missing_title(self):
        self.client.force_login(self.author)
        response = self.client.post(reverse("article_create"), {"body": "Unpublished body"})

        self.assertTemplateUsed(response, "articles/editor.html")
        self.assertFormError(response.context["form"], "title", "This field is required.")
        self.assertFalse(Article.objects.filter(content="Unpublished body").exists())

    def test_edit_prefills_fields_and_preserves_slug_on_title_change(self):
        self.client.force_login(self.author)
        url = reverse("article_edit", args=[self.article.slug])
        initial = self.client.get(url).context["form"].initial
        self.assertEqual(initial["title"], self.article.title)
        self.assertEqual(initial["body"], self.article.content)
        self.assertEqual(initial["tags"], "original")

        response = self.client.post(
            url, {"title": "Updated title", "description": "Updated summary", "body": "Updated body", "tags": "new"}
        )

        self.assertRedirects(response, reverse("article_detail", args=[self.article.slug]))
        original_slug = self.article.slug
        self.article.refresh_from_db()
        self.assertEqual(self.article.slug, original_slug)
        self.assertEqual(self.article.title, "Updated title")
        self.assertEqual(self.article.summary, "Updated summary")
        self.assertEqual(self.article.content, "Updated body")
        self.assertCountEqual(self.article.tags.names(), ["new"])

    def test_other_user_cannot_edit_or_delete_article(self):
        self.client.force_login(self.reader)
        edit = self.client.post(reverse("article_edit", args=[self.article.slug]), {"title": "Changed title"})
        delete = self.client.post(reverse("article_delete", args=[self.article.slug]))

        self.assertEqual(edit.status_code, 404)
        self.assertEqual(delete.status_code, 404)
        self.article.refresh_from_db()
        self.assertEqual(self.article.title, "Original title")

    def test_article_owner_can_delete_with_post(self):
        self.client.force_login(self.author)
        url = reverse("article_delete", args=[self.article.slug])

        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertRedirects(self.client.post(url), reverse("home"), fetch_redirect_response=False)
        self.assertFalse(Article.objects.filter(pk=self.article.pk).exists())

    def test_detail_renders_markdown_for_anonymous_reader(self):
        response = self.client.get(reverse("article_detail", args=[self.article.slug]))

        self.assertContains(response, "<strong>Bold text</strong>", html=True)
        self.assertFalse(response.context["article"].is_favorite)

    def test_missing_article_uses_article_not_found_template(self):
        response = self.client.get(reverse("article_detail", args=["missing"]))

        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, "articles/detail_404.html")

    def test_htmx_favorite_toggles_membership_and_updates_count(self):
        self.article.favorites.add(self.author)
        self.client.force_login(self.reader)
        url = reverse("article_favorite", args=[self.article.slug])

        for is_favorite, count in ((True, 2), (False, 1)):
            with self.subTest(is_favorite=is_favorite):
                response = self.client.post(url, headers={"HX-Request": "true"})

                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, "partials/favorite_button.html")
                self.assertEqual(response.context["article"].is_favorite, is_favorite)
                self.assertEqual(response.context["article"].num_favorites, count)
                self.assertEqual(self.article.favorites.filter(pk=self.reader.pk).exists(), is_favorite)


class FeedTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.reader = User.objects.create_user("reader@example.com", username="reader")
        cls.writer = User.objects.create_user("writer@example.com", username="writer")
        cls.writer.followers.add(cls.reader)
        cls.first = Article.objects.create(author=cls.writer, title="First article")
        cls.first.tags.add("django")
        cls.latest = Article.objects.create(author=cls.reader, title="Latest article")

    def setUp(self):
        cache.delete("all_tags")
        self.addCleanup(cache.delete, "all_tags")

    def test_global_feed_orders_articles_newest_first_and_handles_non_numeric_page(self):
        response = self.client.get(reverse("home"), {"page": "invalid"})

        self.assertTemplateUsed(response, "articles/home.html")
        self.assertEqual(response.context["articles"], [self.latest, self.first])
        self.assertEqual(response.context["page"], 1)

    def test_second_page_contains_only_remaining_articles(self):
        for number in range(9):
            Article.objects.create(author=self.writer, title=f"Additional article {number}")

        first_page = self.client.get(reverse("home"))
        second_page = self.client.get(reverse("home"), {"page": 2})

        self.assertEqual(len(first_page.context["articles"]), 10)
        self.assertNotIn(self.first, first_page.context["articles"])
        self.assertEqual(second_page.context["articles"], [self.first])
        self.assertEqual(list(second_page.context["pages"]), [1, 2])

    def test_htmx_tag_feed_renders_filtered_fragment(self):
        response = self.client.get(reverse("tag", args=["django"]), headers={"HX-Request": "true"})

        self.assertTemplateUsed(response, "partials/feed_content.html")
        self.assertTemplateNotUsed(response, "base.html")
        self.assertEqual(response.context["articles"], [self.first])
        self.assertEqual(response.context["active_tag"], "django")

    def test_following_feed_requires_login(self):
        response = self.client.get(reverse("home"), {"feed": "following"})

        self.assertRedirects(response, reverse("login"), fetch_redirect_response=False)

    def test_following_feed_shows_articles_from_followed_authors(self):
        self.client.force_login(self.reader)
        response = self.client.get(reverse("home"), {"feed": "following"})

        self.assertEqual(response.context["active_tab"], "following")
        self.assertEqual(response.context["articles"], [self.first])


class SeedDataTests(TestCase):
    def test_seed_data_can_be_run_twice_without_creating_duplicates(self):
        for _ in range(2):
            call_command("seed_data", stdout=StringIO())

        self.assertCountEqual(User.objects.values_list("username", flat=True), ["johndoe", "janedoe"])
        self.assertEqual(Article.objects.filter(author__username="johndoe", tags__name="webdev").count(), 5)
        self.assertEqual(Article.objects.filter(author__username="janedoe", tags__name="django").count(), 3)
        self.assertEqual(Article.objects.count(), 8)
