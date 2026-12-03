"""Test news application API access, permissions and notifications."""
from unittest.mock import Mock, patch

from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from .models import Article, Newsletter, Publisher, User


class NewsAPITests(TestCase):
    """Test article access, role permissions and approval notifications."""

    def setUp(self):
        """Create test users and articles for API tests."""
        self.client = APIClient()

        self.reader = User.objects.create_user(
            username="test_reader",
            password="TestPassword123",
            role=User.Role.READER,
            email="reader@example.com",
        )

        self.journalist = User.objects.create_user(
            username="test_journalist",
            email="test_journalist@example.com",
            password="TestPassword123",
            role=User.Role.JOURNALIST,
        )

        self.other_journalist = User.objects.create_user(
            username="other_journalist",
            email="other_journalist@example.com",
            password="TestPassword123",
            role=User.Role.JOURNALIST,
        )

        self.editor = User.objects.create_user(
            username="test_editor",
            email="test_editor@example.com",
            password="TestPassword123",
            role=User.Role.EDITOR,
        )

        self.publisher = Publisher.objects.create(
            name="News API Test Publisher",
        )
        self.publisher.editors.add(self.editor)
        self.publisher.journalists.add(self.journalist)

        self.approved_article = Article.objects.create(
            title="Approved Test Article",
            content="This article is approved.",
            author=self.journalist,
            publisher=self.publisher,
            approved=True,
        )

        self.pending_article = Article.objects.create(
            title="Pending Test Article",
            content="This article is awaiting approval.",
            author=self.journalist,
            publisher=self.publisher,
            approved=False,
        )

    def test_unauthenticated_users_cannot_access_protected_api_endpoints(self):
        """Verify that protected API endpoints reject unauthenticated users."""

        get_endpoints = [
            "/api/articles/",
            "/api/articles/subscribed/",
            f"/api/articles/{self.approved_article.id}/",
            "/api/newsletters/",
        ]

        for endpoint in get_endpoints:
            with self.subTest(endpoint=endpoint):
                response = self.client.get(endpoint)

                self.assertEqual(
                    response.status_code,
                    status.HTTP_401_UNAUTHORIZED,
                )

        post_endpoints = [
            "/api/articles/",
            "/api/newsletters/",
            f"/api/articles/{self.pending_article.id}/approve/",
            "/api/approved/",
        ]

        for endpoint in post_endpoints:
            with self.subTest(endpoint=endpoint):
                response = self.client.post(endpoint, {}, format="json")

                self.assertEqual(
                    response.status_code,
                    status.HTTP_401_UNAUTHORIZED,
                )

    def test_user_can_obtain_api_token(self):
        """Verify that a user can obtain an API authentication token."""
        response = self.client.post(
            "/api/token/",
            {
                "username": "test_reader",
                "password": "TestPassword123",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )
        self.assertIn("token", response.data)

    def test_invalid_credentials_cannot_obtain_api_token(self):
        """Verify that invalid credentials cannot obtain an API token."""
        response = self.client.post(
            "/api/token/",
            {
                "username": "test_reader",
                "password": "WrongPassword123",
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_reader_can_retrieve_approved_article(self):
        """Verify that a reader can retrieve an approved article."""
        self.client.force_authenticate(user=self.reader)

        response = self.client.get(
            f"/api/articles/{self.approved_article.id}/"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            response.data["id"],
            self.approved_article.id,
        )

    def test_reader_only_sees_approved_articles(self):
        """Verify that readers only see approved articles."""
        self.client.force_authenticate(user=self.reader)

        response = self.client.get("/api/articles/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(
            response.data[0]["id"],
            self.approved_article.id,
        )

    def test_reader_cannot_create_article(self):
        """Verify that readers cannot create articles through the API."""
        self.client.force_authenticate(user=self.reader)

        response = self.client.post(
            "/api/articles/",
            {
                "title": "Reader Article",
                "content": "Readers cannot publish articles.",
            },
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_journalist_can_create_article(self):
        """Verify that journalists can create articles through the API."""
        self.client.force_authenticate(user=self.journalist)

        response = self.client.post(
            "/api/articles/",
            {
                "title": "New Journalist Article",
                "content": "This article was created through the API.",
            },
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )
        self.assertEqual(response.data["author"], self.journalist.id)
        self.assertFalse(response.data["approved"])

    def test_reader_only_receives_subscribed_articles(self):
        """Verify that readers receive articles from subscribed journalists."""
        self.reader.journalist_subscriptions.add(self.journalist)

        self.client.force_authenticate(user=self.reader)

        Article.objects.create(
            title="Another Journalist Article",
            content="This journalist is not subscribed to.",
            author=self.other_journalist,
            approved=True,
        )

        response = self.client.get("/api/articles/subscribed/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(
            response.data[0]["author"],
            self.journalist.id,
        )

    def test_journalist_cannot_edit_another_journalists_article(self):
        """Verify that journalists cannot edit another journalist's article."""
        self.client.force_authenticate(user=self.other_journalist)

        response = self.client.put(
            f"/api/articles/{self.approved_article.id}/",
            {
                "title": "Unauthorised Edit",
                "content": "This edit should not be allowed.",
            },
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_404_NOT_FOUND,
        )

    @patch("news.services.requests.post")
    @patch("news.services.send_mail")
    def test_editor_approval_sends_notifications(
        self,
        mock_send_mail,
        mock_requests_post,
    ):
        """Verify that article approval triggers email and
        webhook notifications."""
        self.reader.journalist_subscriptions.add(self.journalist)

        token = Token.objects.create(user=self.editor)
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Token {token.key}"
        )

        mock_send_mail.return_value = 1

        mock_webhook_response = Mock()
        mock_webhook_response.raise_for_status.return_value = None
        mock_requests_post.return_value = mock_webhook_response

        response = self.client.post(
            f"/api/articles/{self.pending_article.id}/approve/"
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["article"]["approved"])
        self.assertEqual(response.data["notification_emails_sent"], 1)
        self.assertIsNone(response.data["email_error"])
        self.assertTrue(response.data["webhook_sent"])
        self.assertIsNone(response.data["webhook_error"])

        mock_send_mail.assert_called_once()
        self.assertIn(
            "reader@example.com",
            mock_send_mail.call_args.kwargs["recipient_list"],
        )

        mock_requests_post.assert_called_once()

    @patch("news.services.requests.post")
    @patch("news.services.send_mail")
    def test_website_editor_approval_sends_notifications(
        self,
        mock_send_mail,
        mock_requests_post,
    ):
        """Verify that website approval triggers email and
        webhook notifications."""
        self.reader.journalist_subscriptions.add(self.journalist)

        self.assertTrue(
            self.client.login(
                username="test_editor",
                password="TestPassword123",
            )
        )

        mock_send_mail.return_value = 1

        mock_webhook_response = Mock()
        mock_webhook_response.raise_for_status.return_value = None
        mock_requests_post.return_value = mock_webhook_response

        response = self.client.post(
            f"/articles/{self.pending_article.id}/approve/"
        )

        self.assertEqual(response.status_code, 302)

        self.pending_article.refresh_from_db()
        self.assertTrue(self.pending_article.approved)

        mock_send_mail.assert_called_once()
        self.assertIn(
            "reader@example.com",
            mock_send_mail.call_args.kwargs["recipient_list"],
        )

        mock_requests_post.assert_called_once()

    def test_webhook_rejects_unapproved_article(self):
        """Verify that the webhook rejects articles awaiting approval."""
        self.client.force_authenticate(user=self.editor)

        response = self.client.post(
            "/api/approved/",
            {"article_id": self.pending_article.id},
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_editor_can_delete_article(self):
        """Verify that editors can delete articles."""
        self.client.force_authenticate(user=self.editor)

        response = self.client.delete(
            f"/api/articles/{self.approved_article.id}/"
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_204_NO_CONTENT,
        )
        self.assertFalse(
            Article.objects.filter(
                id=self.approved_article.id
            ).exists()
        )

    def test_journalist_can_create_newsletter(self):
        """Verify that journalists can create newsletters."""
        self.client.force_authenticate(user=self.journalist)
        response = self.client.post(
            "/api/newsletters/",
            {
                "title": "Weekly News",
                "description": "A weekly news update.",
                "articles": [self.approved_article.id],
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["author"], self.journalist.id)

    def test_editor_can_create_newsletter(self):
        """Verify that editors can create newsletters."""
        self.client.force_authenticate(user=self.editor)
        response = self.client.post(
            "/api/newsletters/",
            {
                "title": "Editor's Newsletter",
                "description": "An editorial news update.",
                "articles": [self.approved_article.id],
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["author"], self.editor.id)

    def test_reader_cannot_create_newsletter(self):
        """Verify that readers cannot create newsletters."""
        self.client.force_authenticate(user=self.reader)
        response = self.client.post(
            "/api/newsletters/",
            {
                "title": "Reader Newsletter",
                "description": "This should not be allowed.",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_reader_can_view_newsletters(self):
        """Verify that readers can view newsletters."""
        newsletter = Newsletter.objects.create(
            title="Public Newsletter",
            description="A newsletter for readers.",
            author=self.journalist,
        )
        self.client.force_authenticate(user=self.reader)
        response = self.client.get("/api/newsletters/")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["id"], newsletter.id)

    def test_journalist_cannot_edit_another_journalists_newsletter(self):
        """Verify that journalists cannot edit another
        journalist's newsletter."""
        newsletter = Newsletter.objects.create(
            title="Another Journalist's Newsletter",
            description="Owned by another journalist.",
            author=self.journalist,
        )
        self.client.force_authenticate(user=self.other_journalist)
        response = self.client.put(
            f"/api/newsletters/{newsletter.id}/",
            {
                "title": "Unauthorised Change",
                "description": "This edit should be blocked.",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_editor_can_edit_another_journalists_newsletter(self):
        """Verify that editors can edit another journalist's newsletter."""
        newsletter = Newsletter.objects.create(
            title="Journalist Newsletter",
            description="Original description.",
            author=self.journalist,
        )
        self.client.force_authenticate(user=self.editor)
        response = self.client.patch(
            f"/api/newsletters/{newsletter.id}/",
            {"title": "Editor's Updated Title"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        newsletter.refresh_from_db()
        self.assertEqual(newsletter.title, "Editor's Updated Title")

    def test_journalist_can_use_associated_publisher(self):
        """Verify that journalists can use their associated publishers."""
        publisher = Publisher.objects.create(
            name="Associated Publisher",
            description="A publisher associated with the journalist.",
        )
        publisher.journalists.add(self.journalist)

        self.client.force_authenticate(user=self.journalist)

        response = self.client.post(
            "/api/articles/",
            {
                "title": "Publisher Article",
                "content": "An article for an associated publisher.",
                "publisher": publisher.id,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )
        self.assertEqual(response.data["publisher"], publisher.id)

    def test_journalist_cannot_use_unassociated_publisher(self):
        """Verify that journalists cannot use unassociated publishers."""
        publisher = Publisher.objects.create(
            name="Unassociated Publisher",
            description="A publisher not associated with the journalist.",
        )

        self.client.force_authenticate(user=self.journalist)

        response = self.client.post(
            "/api/articles/",
            {
                "title": "Unauthorised Publisher Article",
                "content": "This article should be rejected.",
                "publisher": publisher.id,
            },
            format="json",
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            Article.objects.filter(
                title="Unauthorised Publisher Article"
            ).count(),
            0,
        )

    def test_reader_only_receives_articles_from_subscribed_publishers(self):
        """Verify that readers only receive articles from
        subscribed publishers."""
        subscribed_publisher = Publisher.objects.create(
            name="Subscribed Publisher",
            description="A publisher the reader follows.",
        )

        other_publisher = Publisher.objects.create(
            name="Other Publisher",
            description="A publisher the reader does not follow.",
        )

        self.reader.publisher_subscriptions.add(subscribed_publisher)

        subscribed_article = Article.objects.create(
            title="Subscribed Publisher Article",
            content="This article belongs to the subscribed publisher.",
            author=self.journalist,
            publisher=subscribed_publisher,
            approved=True,
        )

        Article.objects.create(
            title="Other Publisher Article",
            content="This article belongs to another publisher.",
            author=self.journalist,
            publisher=other_publisher,
            approved=True,
        )

        self.client.force_authenticate(user=self.reader)

        response = self.client.get("/api/articles/subscribed/")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(
            response.data[0]["id"],
            subscribed_article.id,
        )


class WebsiteArticlePublishingTests(TestCase):
    """Test independent and publisher-linked website article publishing."""

    def setUp(self):
        """Create a journalist and an associated publisher."""
        self.journalist = User.objects.create_user(
            username="publishing_journalist",
            email="publishing_journalist@example.com",
            password="TestPassword123",
            role=User.Role.JOURNALIST,
        )
        self.publisher = Publisher.objects.create(
            name="Publishing Test Publisher",
        )
        self.publisher.journalists.add(self.journalist)
        self.client.force_login(self.journalist)

    @patch(
        "news.views.notify_article_approved",
        return_value={
            "email_error": None,
            "webhook_error": None,
        },
    )
    def test_journalist_can_publish_independent_article(
        self, notify_mock
    ):
        """Verify independent articles are published immediately."""
        response = self.client.post(
            reverse("article_create"),
            {
                "title": "Independent Article",
                "content": "This article is published independently.",
                "publisher": "",
            },
        )

        self.assertRedirects(response, reverse("article_list"))

        article = Article.objects.get(title="Independent Article")
        self.assertEqual(article.author, self.journalist)
        self.assertIsNone(article.publisher)
        self.assertTrue(article.approved)
        notify_mock.assert_called_once()

    @patch("news.views.notify_article_approved")
    def test_publisher_article_waits_for_editor_approval(
        self, notify_mock
    ):
        """Verify publisher articles remain pending for editor approval."""
        response = self.client.post(
            reverse("article_create"),
            {
                "title": "Publisher Article",
                "content": "This article requires editor approval.",
                "publisher": self.publisher.pk,
            },
        )

        self.assertRedirects(response, reverse("article_list"))

        article = Article.objects.get(title="Publisher Article")
        self.assertEqual(article.author, self.journalist)
        self.assertEqual(article.publisher, self.publisher)
        self.assertFalse(article.approved)
        notify_mock.assert_not_called()


class PublisherArticleOwnershipTests(TestCase):
    """Test editors can manage only their assigned publishers' articles."""

    def setUp(self):
        """Create two editors with separate publishers and pending articles."""
        self.editor_one = User.objects.create_user(
            username="ownership_editor_one",
            email="ownership_editor_one@example.com",
            password="TestPassword123",
            role=User.Role.EDITOR,
        )
        self.editor_two = User.objects.create_user(
            username="ownership_editor_two",
            email="ownership_editor_two@example.com",
            password="TestPassword123",
            role=User.Role.EDITOR,
        )
        self.journalist = User.objects.create_user(
            username="ownership_journalist",
            email="ownership_journalist@example.com",
            password="TestPassword123",
            role=User.Role.JOURNALIST,
        )

        self.publisher_one = Publisher.objects.create(
            name="Ownership Publisher One",
        )
        self.publisher_two = Publisher.objects.create(
            name="Ownership Publisher Two",
        )
        self.publisher_one.editors.add(self.editor_one)
        self.publisher_two.editors.add(self.editor_two)

        self.article_one = Article.objects.create(
            title="Editor One Pending Article",
            content="Pending article for editor one.",
            author=self.journalist,
            publisher=self.publisher_one,
        )
        self.article_two = Article.objects.create(
            title="Editor Two Pending Article",
            content="Pending article for editor two.",
            author=self.journalist,
            publisher=self.publisher_two,
        )

        self.api_client = APIClient()

    def test_pending_page_shows_only_assigned_publishers_articles(self):
        """Verify editors see only pending articles from their publishers."""
        self.client.force_login(self.editor_one)

        response = self.client.get(reverse("pending_articles"))

        self.assertEqual(response.status_code, 200)
        visible_ids = list(
            response.context["articles"].values_list("pk", flat=True)
        )
        self.assertEqual(visible_ids, [self.article_one.pk])
        self.assertNotIn(self.article_two.pk, visible_ids)

    def test_editor_cannot_update_or_delete_another_publishers_article(self):
        """Verify update and delete access follows publisher ownership."""
        self.client.force_login(self.editor_one)

        update_response = self.client.get(
            reverse("article_update", args=[self.article_two.pk])
        )
        delete_response = self.client.get(
            reverse("article_delete", args=[self.article_two.pk])
        )
        delete_post_response = self.client.post(
            reverse("article_delete", args=[self.article_two.pk])
        )

        self.assertEqual(update_response.status_code, 403)
        self.assertEqual(delete_response.status_code, 403)
        self.assertEqual(delete_post_response.status_code, 403)
        self.assertTrue(
            Article.objects.filter(pk=self.article_two.pk).exists()
        )

    def test_editor_cannot_approve_another_publishers_article(self):
        """Verify website approval is restricted to assigned publishers."""
        self.client.force_login(self.editor_one)

        response = self.client.post(
            reverse("article_approve", args=[self.article_two.pk])
        )

        self.assertEqual(response.status_code, 404)
        self.article_two.refresh_from_db()
        self.assertFalse(self.article_two.approved)

    def test_editor_api_access_is_limited_to_assigned_pending_articles(self):
        """Verify API retrieval, update and deletion respect ownership."""
        self.api_client.force_authenticate(user=self.editor_one)

        own_response = self.api_client.get(
            reverse("api_article_detail", args=[self.article_one.pk])
        )
        other_response = self.api_client.get(
            reverse("api_article_detail", args=[self.article_two.pk])
        )
        update_response = self.api_client.put(
            reverse("api_article_detail", args=[self.article_two.pk]),
            {
                "title": "Unauthorised change",
                "content": "This change must not be saved.",
            },
            format="json",
        )
        delete_response = self.api_client.delete(
            reverse("api_article_detail", args=[self.article_two.pk])
        )

        self.assertEqual(own_response.status_code, status.HTTP_200_OK)
        self.assertEqual(other_response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(
            update_response.status_code, status.HTTP_404_NOT_FOUND
        )
        self.assertEqual(
            delete_response.status_code, status.HTTP_404_NOT_FOUND
        )
        self.assertTrue(
            Article.objects.filter(pk=self.article_two.pk).exists()
        )

    def test_editor_cannot_approve_unassigned_article_through_api(self):
        """Verify API approval is restricted to assigned publishers."""
        self.api_client.force_authenticate(user=self.editor_one)

        response = self.api_client.post(
            reverse("api_article_approve", args=[self.article_two.pk])
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.article_two.refresh_from_db()
        self.assertFalse(self.article_two.approved)

    def test_deleting_publisher_preserves_its_articles(self):
        """Verify publisher deletion does not delete associated articles."""
        article_id = self.article_one.pk

        self.publisher_one.delete()

        article = Article.objects.get(pk=article_id)
        self.assertIsNone(article.publisher)


class PublisherManagementTests(TestCase):
    """Test publisher creation and role-based access."""

    def setUp(self):
        """Create an editor and journalist."""
        self.editor = User.objects.create_user(
            username="publisher_editor",
            email="publisher_editor@example.com",
            password="TestPassword123",
            role=User.Role.EDITOR,
        )
        self.journalist = User.objects.create_user(
            username="publisher_journalist",
            email="publisher_journalist@example.com",
            password="TestPassword123",
            role=User.Role.JOURNALIST,
        )

    def test_editor_can_create_publisher_and_assign_journalist(self):
        """Verify editors can create publishers and assign members."""
        self.client.force_login(self.editor)

        response = self.client.post(
            reverse("publisher_create"),
            {
                "name": "New Test Publisher",
                "description": "A publisher created by an editor.",
                "editors": [],
                "journalists": [self.journalist.pk],
            },
        )

        self.assertRedirects(response, reverse("publisher_list"))

        publisher = Publisher.objects.get(name="New Test Publisher")
        self.assertTrue(publisher.editors.filter(pk=self.editor.pk).exists())
        self.assertTrue(
            publisher.journalists.filter(pk=self.journalist.pk).exists()
        )

    def test_journalist_cannot_manage_publishers(self):
        """Verify journalists cannot access publisher management."""
        self.client.force_login(self.journalist)

        for url_name in ["publisher_list", "publisher_create"]:
            response = self.client.get(reverse(url_name))
            self.assertEqual(response.status_code, 403)


class WebsiteSubscriptionTests(TestCase):
    """Test website subscription management and access permissions."""

    def setUp(self):
        """Create users and a publisher for website subscription tests."""
        self.reader = User.objects.create_user(
            username="subscription_reader",
            email="subscription_reader@example.com",
            password="TestPassword123",
            role=User.Role.READER,
        )

        self.journalist = User.objects.create_user(
            username="subscription_journalist",
            email="subscription_journalist@example.com",
            password="TestPassword123",
            role=User.Role.JOURNALIST,
        )

        self.other_journalist = User.objects.create_user(
            username="other_subscription_journalist",
            email="other_subscription_journalist@example.com",
            password="TestPassword123",
            role=User.Role.JOURNALIST,
        )

        self.editor = User.objects.create_user(
            username="subscription_editor",
            email="subscription_editor@example.com",
            password="TestPassword123",
            role=User.Role.EDITOR,
        )

        self.publisher = Publisher.objects.create(
            name="Subscription Test Publisher",
            description="Publisher for website subscription tests.",
        )

    def test_reader_can_view_subscription_management_page(self):
        """Verify that readers can open the subscription page."""
        self.client.login(
            username="subscription_reader",
            password="TestPassword123",
        )

        response = self.client.get(
            reverse("manage_subscriptions")
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "news/manage_subscriptions.html",
        )

    def test_reader_can_save_journalist_and_publisher_subscriptions(self):
        """Verify that readers can save both types of subscriptions."""
        self.client.login(
            username="subscription_reader",
            password="TestPassword123",
        )

        response = self.client.post(
            reverse("manage_subscriptions"),
            {
                "journalists": [self.journalist.pk],
                "publishers": [self.publisher.pk],
            },
        )

        self.assertRedirects(
            response,
            reverse("manage_subscriptions"),
        )

        self.assertTrue(
            self.reader.journalist_subscriptions.filter(
                pk=self.journalist.pk
            ).exists()
        )

        self.assertTrue(
            self.reader.publisher_subscriptions.filter(
                pk=self.publisher.pk
            ).exists()
        )

    def test_journalists_and_editors_cannot_access_reader_pages(self):
        """Verify that non-readers cannot access subscription pages."""
        for user in [self.journalist, self.editor]:
            self.client.force_login(user)

            for url_name in [
                "manage_subscriptions",
                "subscribed_articles",
            ]:
                response = self.client.get(reverse(url_name))
                self.assertEqual(response.status_code, 403)

    def test_reader_sees_only_approved_subscribed_articles(self):
        """Verify that readers see approved articles from subscriptions."""
        self.reader.journalist_subscriptions.add(self.journalist)
        self.reader.publisher_subscriptions.add(self.publisher)

        journalist_article = Article.objects.create(
            title="Subscribed Journalist Article",
            content="Approved journalist article.",
            author=self.journalist,
            approved=True,
        )

        Article.objects.create(
            title="Pending Journalist Article",
            content="This article is not approved.",
            author=self.journalist,
            approved=False,
        )

        publisher_article = Article.objects.create(
            title="Subscribed Publisher Article",
            content="Approved publisher article.",
            author=self.other_journalist,
            publisher=self.publisher,
            approved=True,
        )

        Article.objects.create(
            title="Unsubscribed Journalist Article",
            content="This journalist is not subscribed to.",
            author=self.other_journalist,
            approved=True,
        )

        self.client.login(
            username="subscription_reader",
            password="TestPassword123",
        )

        response = self.client.get(
            reverse("subscribed_articles")
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "news/subscribed_articles.html",
        )

        displayed_articles = list(response.context["articles"])

        self.assertEqual(
            {article.pk for article in displayed_articles},
            {journalist_article.pk, publisher_article.pk},
        )


class NewsletterWebsiteDeletionTests(TestCase):
    """Test website newsletter deletion permissions."""
    # Existing newsletter deletion tests remain unchanged

    def setUp(self):
        """Create users and a newsletter for website deletion tests."""
        self.reader = User.objects.create_user(
            username="website_reader",
            email="website_reader@example.com",
            password="TestPassword123",
            role=User.Role.READER,
        )

        self.journalist = User.objects.create_user(
            username="website_journalist",
            email="website_journalist@example.com",
            password="TestPassword123",
            role=User.Role.JOURNALIST,
        )

        self.other_journalist = User.objects.create_user(
            username="other_website_journalist",
            email="other_website_journalist@example.com",
            password="TestPassword123",
            role=User.Role.JOURNALIST,
        )

        self.editor = User.objects.create_user(
            username="website_editor",
            email="website_editor@example.com",
            password="TestPassword123",
            role=User.Role.EDITOR,
        )

        self.newsletter = Newsletter.objects.create(
            title="Test Newsletter",
            description="Newsletter deletion test.",
            author=self.journalist,
        )

        self.delete_url = reverse(
            "newsletter_delete",
            args=[self.newsletter.pk],
        )

    def test_journalist_can_delete_own_newsletter(self):
        """Verify that journalists can delete their own newsletters."""
        self.client.login(
            username="website_journalist",
            password="TestPassword123",
        )

        response = self.client.post(self.delete_url)

        self.assertRedirects(
            response,
            reverse("newsletter_list"),
        )
        self.assertFalse(
            Newsletter.objects.filter(
                pk=self.newsletter.pk
            ).exists()
        )

    def test_journalist_cannot_delete_another_journalists_newsletter(self):
        """Verify that journalists cannot delete another
        journalist's newsletter."""
        self.client.login(
            username="other_website_journalist",
            password="TestPassword123",
        )

        response = self.client.post(self.delete_url)

        self.assertEqual(response.status_code, 403)
        self.assertTrue(
            Newsletter.objects.filter(
                pk=self.newsletter.pk
            ).exists()
        )

    def test_editor_can_delete_another_journalists_newsletter(self):
        """Verify that editors can delete another journalist's newsletter."""
        self.client.login(
            username="website_editor",
            password="TestPassword123",
        )

        response = self.client.post(self.delete_url)

        self.assertRedirects(
            response,
            reverse("newsletter_list"),
        )
        self.assertFalse(
            Newsletter.objects.filter(
                pk=self.newsletter.pk
            ).exists()
        )

    def test_reader_cannot_delete_newsletter(self):
        """Verify that readers cannot delete newsletters."""
        self.client.login(
            username="website_reader",
            password="TestPassword123",
        )

        response = self.client.post(self.delete_url)

        self.assertEqual(response.status_code, 403)
        self.assertTrue(
            Newsletter.objects.filter(
                pk=self.newsletter.pk
            ).exists()
        )

    def test_get_request_displays_confirmation_without_deleting(self):
        """Verify that GET displays confirmation without
        deleting the newsletter."""
        self.client.login(
            username="website_journalist",
            password="TestPassword123",
        )

        response = self.client.get(self.delete_url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "news/newsletter_confirm_delete.html",
        )
        self.assertTrue(
            Newsletter.objects.filter(
                pk=self.newsletter.pk
            ).exists()
        )


class WebsiteRegistrationTests(TestCase):
    """Test public registration for all available user roles."""

    def test_users_can_register_with_each_available_role(self):
        """Verify Reader, Journalist and Editor registration."""
        for role in User.Role.values:
            username = f"registration_{role.lower()}"

            response = self.client.post(
                reverse("register"),
                {
                    "username": username,
                    "email": f"{username}@example.com",
                    "first_name": "Test",
                    "last_name": "User",
                    "role": role,
                    "password1": "CapstoneTestPass!2026",
                    "password2": "CapstoneTestPass!2026",
                },
                HTTP_HOST="testserver",
            )

            self.assertEqual(response.status_code, 302)
            self.assertRedirects(
                response,
                reverse("login"),
                fetch_redirect_response=False,
            )

            user = User.objects.get(username=username)
            self.assertEqual(user.role, role)
