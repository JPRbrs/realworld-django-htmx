from articles.models import Article
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from comments.models import Comment

User = get_user_model()


class CommentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.writer = User.objects.create_user("writer@example.com", username="writer")
        cls.reader = User.objects.create_user("reader@example.com", username="reader")
        cls.other_user = User.objects.create_user("other@example.com", username="other")
        cls.article = Article.objects.create(author=cls.writer, title="First article")
        cls.comment = Comment.objects.create(article=cls.article, author=cls.reader, content="First comment")
        cls.create_url = reverse("comment_create", args=[cls.article.slug])
        cls.delete_url = reverse("comment_delete", args=[cls.article.slug, cls.comment.pk])

    def test_create_requires_login(self):
        response = self.client.post(self.create_url, {"body": "Anonymous comment"})

        self.assertRedirects(response, f"{reverse('login')}?next={self.create_url}", fetch_redirect_response=False)
        self.assertEqual(Comment.objects.filter(article=self.article).count(), 1)

    def test_htmx_create_persists_trimmed_comment_and_returns_newest_first(self):
        self.client.force_login(self.other_user)
        response = self.client.post(self.create_url, {"body": "  A new comment  "}, headers={"HX-Request": "true"})

        self.assertContains(response, "A new comment")
        self.assertTemplateUsed(response, "partials/comment_list.html")
        comment = Comment.objects.get(article=self.article, author=self.other_user)
        self.assertEqual(comment.content, "A new comment")
        self.assertEqual(list(response.context["comments"]), [comment, self.comment])

    def test_blank_comment_is_not_created(self):
        self.client.force_login(self.reader)
        response = self.client.post(self.create_url, {"body": " \n "})

        self.assertRedirects(response, reverse("article_detail", args=[self.article.slug]))
        self.assertEqual(Comment.objects.filter(article=self.article).count(), 1)

    def test_unrelated_user_cannot_delete_comment(self):
        self.client.force_login(self.other_user)
        response = self.client.post(self.delete_url)

        self.assertEqual(response.status_code, 403)
        self.assertTrue(Comment.objects.filter(pk=self.comment.pk).exists())

    def test_comment_author_can_delete_with_post(self):
        self.client.force_login(self.reader)

        self.assertEqual(self.client.get(self.delete_url).status_code, 405)
        self.assertTrue(Comment.objects.filter(pk=self.comment.pk).exists())
        response = self.client.post(self.delete_url)
        self.assertRedirects(response, reverse("article_detail", args=[self.article.slug]))
        self.assertFalse(Comment.objects.filter(pk=self.comment.pk).exists())

    def test_article_author_can_delete_comment_and_get_updated_fragment(self):
        self.client.force_login(self.writer)
        response = self.client.post(self.delete_url, headers={"HX-Request": "true"})

        self.assertNotContains(response, self.comment.content)
        self.assertTemplateUsed(response, "partials/comment_list.html")
        self.assertFalse(Comment.objects.filter(pk=self.comment.pk).exists())

    def test_comment_cannot_be_deleted_through_another_articles_url(self):
        self.client.force_login(self.reader)
        other_article = Article.objects.create(author=self.reader, title="Another article")
        response = self.client.post(reverse("comment_delete", args=[other_article.slug, self.comment.pk]))

        self.assertEqual(response.status_code, 404)
        self.assertTrue(Comment.objects.filter(pk=self.comment.pk).exists())
