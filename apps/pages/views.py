from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render, get_object_or_404
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, HttpResponse, JsonResponse
from django.urls import reverse
from django.views.decorators.http import require_POST
from apps.catalog.models import Product, Category, Review
from .forms import CommunityPostForm, ContactForm
from .models import (
    CommunityPost, CommunityPostLike,
    CommunityPostComment, Inquiry, ReviewComment,
)
from django.db.models import Count, Exists, OuterRef, Prefetch, Q


def _static_page(request, template, extra=None):
    ctx = extra or {}
    return render(request, f"pages/{template}.html", ctx)


def _legal_canonical_path(slug):
    """Канонический «чистый» URL юридического документа (защита от дублей)."""
    mapping = {
        "public_offer": "/offer/",
        "privacy": "/privacy/",
        "user_agreement": "/user-agreement/",
        "return_money": "/return-money-doc/",
        "shipment_and_payment": "/delivery/",
        "cookies": "/cookies/",
        "pd_consent": "/pd-consent/",
    }
    return mapping.get(slug)


def legal_document(request, slug):
    """Render admin-managed legal document (public offer, privacy, etc.)."""
    from django.shortcuts import get_object_or_404
    from .models import LegalDocument

    doc = get_object_or_404(LegalDocument, slug=slug, is_active=True)
    context = {
        "doc": doc,
        "page_title": doc.title,
        "meta_description": doc.meta_description,
        "canonical_path": _legal_canonical_path(slug),
    }
    return render(request, "pages/legal_document.html", context)


def about(request):
    return _static_page(request, "about")


def faq(request):
    return _static_page(request, "faq")


def how_to_choose_coffee(request):
    return _static_page(request, "how_to_choose_coffee")


def grind_converter(request):
    return _static_page(request, "grind_converter")


def shipment_and_payment(request):
    return _static_page(request, "shipment_and_payment")


def delivery(request):
    return render(request, "pages/delivery.html")


def payment(request):
    return render(request, "pages/payment.html")


def discount_system(request):
    return _static_page(request, "discount_system")


def return_money(request):
    return _static_page(request, "return_money")


def coffee_in_office(request):
    return _inquiry_page(request, "coffee_in_office", "Кофе в офис", Inquiry.FormType.COFFEE_OFFICE)


def disabled(request):
    products = Product.objects.filter(is_active=False).select_related("category")[:50]
    return render(request, "pages/disabled.html", {"products": products})


def contact_us(request):
    return _inquiry_page(request, "contact_us", "Контактная форма", Inquiry.FormType.CONTACT)


def partners(request):
    return _inquiry_page(request, "partners", "Партнёрство", Inquiry.FormType.PARTNER)


def _inquiry_page(request, template, subject, form_type):
    import logging
    from django.core.cache import cache
    from django.core.mail import EmailMessage
    from django.utils.crypto import salted_hmac
    from .contact_delivery import ContactDeliveryError, recipient_address

    form = ContactForm(request.POST if request.method == "POST" else None)
    status = 200
    sent_key = "contact_sent_" + template
    sent = request.session.pop(sent_key, False) if request.method != "POST" else False
    if request.method == "POST" and form.is_valid():
        throttle = None
        saved = False
        try:
            if request.session.session_key is None:
                request.session.create()
            throttle = "contact:" + salted_hmac("contact-form", request.session.session_key + ":" + template).hexdigest()
            if not cache.add(throttle, True, timeout=60):
                form.add_error(None, "Пожалуйста, подождите минуту перед повторной отправкой.")
                status = 429
            else:
                cleaned = form.cleaned_data
                phone = (cleaned.get("phone") or "").strip()
                Inquiry.objects.create(
                    form_type=form_type,
                    name=cleaned["name"].strip(),
                    phone=phone,
                    email=cleaned["email"],
                    message=cleaned["message"],
                )
                saved = True
                recipient = recipient_address()
                lines = [
                    "Тема: " + subject,
                    "Имя: " + cleaned["name"].strip(),
                    "Email: " + cleaned["email"],
                ]
                if phone:
                    lines.append("Телефон: " + phone)
                lines.extend(["", cleaned["message"]])
                email = EmailMessage(
                    subject="Заявка с сайта: " + subject,
                    body="\n".join(lines),
                    from_email=settings.DEFAULT_FROM_EMAIL,
                    to=[recipient], reply_to=[cleaned["email"]],
                )
                if email.send(fail_silently=False) != 1:
                    raise ContactDeliveryError("Mail backend did not accept the message")
                request.session[sent_key] = True
                return redirect("pages:" + template)
        except Exception as error:
            if throttle:
                try:
                    cache.delete(throttle)
                except Exception:
                    logging.getLogger(__name__).warning("Contact throttle cleanup failed")
            logging.getLogger(__name__).error("Contact delivery failed: %s", type(error).__name__)
            if saved:
                form.add_error(None, "Заявка сохранена. Письмо не отправлено. Попробуйте позже или свяжитесь с нами по телефону.")
            else:
                form.add_error(None, "Заявку не удалось сохранить. Попробуйте позже или свяжитесь с нами по телефону.")
            status = 503
    elif request.method == "POST":
        status = 400
    return render(request, "pages/" + template + ".html", {"contact_form": form, "contact_sent": sent, "contact_subject": subject}, status=status)


def privacy(request):
    return _static_page(request, "privacy")


def user_agreement(request):
    return _static_page(request, "user_agreement")


def public_offer(request):
    return _static_page(request, "public_offer")


def reels(request):
    from .models import Reel

    return render(
        request,
        "pages/reels.html",
        {"reels": Reel.objects.filter(is_active=True)},
    )


def sitemap_page(request):
    categories = Category.objects.filter(is_active=True, parent__isnull=True).order_by("order")
    pages_list = [
        ("Главная", "/"),
        ("Каталог", "/catalog/"),
        ("Чай", "/tea/"),
        ("Шоколад и сиропы", "/chocolate/"),
        ("Аксессуары", "/accessories/"),
        ("Подарочные наборы", "/giftbox/"),
        ("Отзывы", "/reviews/"),
        ("Блог", "/blog/"),
        ("Шортсы", "/reels/"),
        ("Сообщество", "/community/"),
        ("FAQ", "/faq/"),
        ("Как выбрать кофе", "/how-to-choose-coffee/"),
        ("Доставка", "/delivery/"),
        ("Оплата", "/payment/"),
        ("Система скидок", "/discount-system/"),
        ("Возврат денег", "/return-money/"),
        ("Кофе в офис", "/coffee-in-office/"),
        ("Контакты", "/contacts/"),
        ("Партнёрам", "/partners/"),
        ("Политика конфиденциальности", "/privacy/"),
        ("Пользовательское соглашение", "/user-agreement/"),
        ("Публичная оферта", "/offer/"),
    ]
    return render(request, "pages/sitemap.html", {"categories": categories, "pages_list": pages_list})


def offline(request):
    return render(request, "pages/offline.html")


def robots_txt(request):
    lines = [
        "User-agent: *",
        "Disallow: /admin/",
        "Disallow: /account/",
        "Disallow: /basket/",
        "Disallow: /orders/",
        "Disallow: /api/",
        "Disallow: /users/",
        "Disallow: /warehouse/",
        "Disallow: /ckeditor/",
        "Allow: /",
        "Allow: /feeds/",
        "Allow: /catalog/",
        "Allow: /coffee/",
        "Allow: /product/",
        "Allow: /blog/",
        "Allow: /delivery/",
        "Allow: /payment/",
        "Allow: /contacts/",
        "Allow: /privacy/",
        "Allow: /pd-consent/",
        "Allow: /offer/",
        "Allow: /cookies/",
        "",
        "Sitemap: https://aspectcoffee.ru/sitemap.xml",
    ]
    return HttpResponse("\n".join(lines), content_type="text/plain")


def sitemap_xml(request):
    from xml.sax.saxutils import escape

    def _abs(loc):
        return request.build_absolute_uri(loc) if loc.startswith("/") else loc

    # «Чистые» корневые разделы, которые на самом деле являются 301-редиректами
    # на /catalog/?category=... — их нельзя отдавать в sitemap.
    redirect_aliases = {"/tea", "/chocolate", "/accessories", "/giftbox"}

    # (loc, changefreq, priority, lastmod)
    static_pages = [
        ("/", "weekly", "1.0", None),
        ("/catalog/", "daily", "0.9", None),
        ("/coffee/", "weekly", "0.8", None),
        ("/blog/", "weekly", "0.7", None),
        ("/delivery/", "monthly", "0.6", None),
        ("/payment/", "monthly", "0.6", None),
        ("/contacts/", "monthly", "0.6", None),
        ("/privacy/", "monthly", "0.5", None),
        ("/pd-consent/", "monthly", "0.5", None),
        ("/offer/", "monthly", "0.5", None),
        ("/cookies/", "monthly", "0.5", None),
        ("/user-agreement/", "monthly", "0.4", None),
        ("/faq/", "monthly", "0.6", None),
        ("/how-to-choose-coffee/", "monthly", "0.6", None),
        ("/reviews/", "monthly", "0.6", None),
        ("/reels/", "monthly", "0.5", None),
        ("/community/", "monthly", "0.5", None),
        ("/about/", "monthly", "0.4", None),
        ("/partners/", "monthly", "0.4", None),
    ]

    products = Product.objects.filter(is_active=True).select_related("category")
    categories = Category.objects.filter(is_active=True)
    blog_posts = []
    try:
        from apps.blog.models import BlogPost
        blog_posts = BlogPost.objects.filter(is_published=True)
    except Exception:
        pass

    xml = '<?xml version="1.0" encoding="UTF-8"?>\n'
    xml += '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'

    def url_tag(loc, changefreq, priority, lastmod=None):
        safe = escape(_abs(loc))
        parts = [f"    <loc>{safe}</loc>"]
        if lastmod:
            parts.append(f"    <lastmod>{lastmod}</lastmod>")
        parts.append(f"    <changefreq>{changefreq}</changefreq>")
        parts.append(f"    <priority>{priority}</priority>")
        return "  <url>\n" + "\n".join(parts) + "\n  </url>\n"

    for loc, changefreq, priority, lastmod in static_pages:
        xml += url_tag(loc, changefreq, priority, lastmod)

    for category in categories:
        path = category.get_absolute_url()
        # Не добавляем корневые разделы-редиректы (tea/chocolate/accessories/giftbox).
        if path.rstrip("/") in redirect_aliases:
            continue
        lastmod = category.created_at.date().isoformat()
        xml += url_tag(path, "weekly", "0.8", lastmod)

    for product in products:
        lastmod = product.updated_at.date().isoformat()
        xml += url_tag(product.get_absolute_url(), "weekly", "0.7", lastmod)

    for post in blog_posts:
        lastmod = post.updated_at.date().isoformat()
        xml += url_tag(post.get_absolute_url(), "weekly", "0.6", lastmod)

    xml += "</urlset>"
    return HttpResponse(xml, content_type="application/xml")

def subscription(request):
    return _inquiry_page(request, "subscription", "Подписка на кофе", Inquiry.FormType.SUBSCRIPTION)


def reviews_page(request):
    from django.db.models import Avg, Count, Q
    qs = Review.objects.filter(is_approved=True).select_related("user", "product").prefetch_related(
        Prefetch(
            "public_comments",
            queryset=ReviewComment.objects.filter(is_approved=True)
            .select_related("user")
            .prefetch_related("user__addresses"),
        ),
        "user__addresses",
    )

    agg = qs.aggregate(
        shop_avg=Avg("rating"),
        delivery_avg=Avg("delivery_rating"),
        total=Count("id"),
    )
    shop_avg = round(agg["shop_avg"] or 0, 1)
    delivery_avg = round(agg["delivery_avg"] or 0, 1)
    total_count = agg["total"]

    shop_stars = [(s, qs.filter(rating=s).count()) for s in range(1, 6)]

    delivery_qs = qs.exclude(delivery_rating__isnull=True)
    delivery_stars = [(s, delivery_qs.filter(delivery_rating=s).count()) for s in range(1, 6)]

    operators = list(
        qs.exclude(delivery_operator="")
        .values_list("delivery_operator", flat=True)
        .distinct()
        .order_by("delivery_operator")
    )

    reviews = _prepare_review_threads(qs.order_by("-created_at")[:30])

    return render(request, "pages/reviews.html", {
        "reviews": reviews,
        "shop_avg": shop_avg,
        "delivery_avg": delivery_avg,
        "total_count": total_count,
        "shop_stars": shop_stars,
        "delivery_stars": delivery_stars,
        "operators": operators,
    })


def reviews_ajax(request):
    from django.db.models import Q
    qs = Review.objects.filter(is_approved=True).select_related("user", "product").prefetch_related(
        Prefetch(
            "public_comments",
            queryset=ReviewComment.objects.filter(is_approved=True)
            .select_related("user")
            .prefetch_related("user__addresses"),
        ),
        "user__addresses",
    )

    ratings = request.GET.getlist("rating")
    delivery_ratings = request.GET.getlist("delivery_rating")
    operators = request.GET.getlist("operator")
    q = request.GET.get("q", "").strip()

    if ratings:
        qs = qs.filter(rating__in=[int(r) for r in ratings if r.isdigit()])
    if delivery_ratings:
        qs = qs.filter(delivery_rating__in=[int(r) for r in delivery_ratings if r.isdigit()])
    if operators:
        qs = qs.filter(delivery_operator__in=operators)
    if q:
        qs = qs.filter(Q(text__icontains=q) | Q(delivery_text__icontains=q))

    reviews = _prepare_review_threads(qs.order_by("-created_at")[:60])
    return render(request, "pages/reviews_list_partial.html", {"reviews": reviews, "query": q})


def _prepare_review_threads(reviews):
    prepared = list(reviews)
    for review in prepared:
        comments = [comment for comment in review.public_comments.all() if comment.is_approved]
        by_parent = {}
        for comment in comments:
            comment.author_level = comment.user.get_level()
            comment.author_city = comment.user.get_city()
            by_parent.setdefault(comment.parent_id, []).append(comment)
        for comment in comments:
            comment.thread_replies = by_parent.get(comment.id, [])
        review.top_comments = by_parent.get(None, [])
    return prepared


def community(request, active_tab="best"):
    """Interactive community feed backed by CommunityPost and CommunityPostLike."""
    form = CommunityPostForm()
    if request.method == "POST":
        if not request.user.is_authenticated:
            messages.error(request, "Войдите в аккаунт, чтобы добавить запись.")
            return redirect("/login/?next=/community/")
        if request.user.is_banned_now:
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return JsonResponse({"error": "Вы забанены"}, status=403)
            messages.error(request, request.user.ban_message())
            return redirect("pages:community")
        form = CommunityPostForm(request.POST, request.FILES)
        if form.is_valid():
            post = form.save(commit=False)
            post.user = request.user
            post.is_published = False
            post.save()
            notice = "Ваш пост отправлен на модерацию. Он появится после проверки администратором."
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return JsonResponse({"ok": True, "pending_moderation": True, "message": notice})
            messages.success(request, notice)
            return redirect("pages:community")

    q = request.GET.get("q", "").strip()
    selected_scope = request.GET.get("scope", "all")
    scope_labels = {
        "all": "Везде",
        "authors": "По авторам",
        "products": "По сортам",
    }
    if selected_scope not in scope_labels:
        selected_scope = "all"
    user_id = request.user.id if request.user.is_authenticated else None
    my_like = CommunityPostLike.objects.filter(post_id=OuterRef("pk"), user_id=user_id)
    posts_qs = CommunityPost.objects.filter(is_published=True).select_related("user").prefetch_related(
        Prefetch(
            "comments",
            queryset=CommunityPostComment.objects.filter(is_approved=True)
            .select_related("user")
            .prefetch_related("user__addresses"),
        ),
        "user__addresses",
    )
    if q:
        content_query = Q(title__icontains=q) | Q(text__icontains=q)
        author_query = (
            Q(user__first_name__icontains=q)
            | Q(user__last_name__icontains=q)
            | Q(user__email__icontains=q)
        )
        if selected_scope == "authors":
            posts_qs = posts_qs.filter(author_query)
        elif selected_scope == "products":
            posts_qs = posts_qs.filter(content_query)
        else:
            posts_qs = posts_qs.filter(content_query | author_query)

    posts_qs = posts_qs.annotate(
        like_count=Count("likes", distinct=True),
        comment_count=Count("comments", filter=Q(comments__is_approved=True), distinct=True),
        liked_by_me=Exists(my_like),
    )
    posts_qs = posts_qs.order_by("-created_at")
    posts = list(posts_qs[:24])
    for post in posts:
        post.author_level = post.user.get_level()
        post.author_city = post.user.get_city()
        comments = [comment for comment in post.comments.all() if comment.is_approved]
        by_parent = {}
        for comment in comments:
            comment.author_level = comment.user.get_level()
            comment.author_city = comment.user.get_city()
            by_parent.setdefault(comment.parent_id, []).append(comment)
        for comment in comments:
            comment.thread_replies = by_parent.get(comment.id, [])
        post.top_comments = by_parent.get(None, [])
    context = {
        "form": form,
        "community_posts": posts,
        "active_tab": active_tab,
        "query": q,
        "selected_scope": selected_scope,
        "selected_scope_label": scope_labels[selected_scope],
        "show_channels": active_tab == "channels",
        "current_user_level": request.user.get_level() if request.user.is_authenticated else None,
        "community_channels": [
            {"title": "Заваривание", "description": "Рецепты, вода и настройки кофейных устройств"},
            {"title": "Новинки Aspect Coffee", "description": "Обсуждаем свежую обжарку и сезонные сорта"},
            {"title": "Встречи и дегустации", "description": "Анонсы событий и встречи любителей кофе"},
        ],
    }
    return render(request, "pages/community_live.html", context)


def community_new(request):
    return community(request, active_tab="new")


def community_channels(request):
    return community(request, active_tab="channels")


def community_rules(request):
    return _static_page(request, "community_rules")


@login_required
@require_POST
def community_post_delete(request, pk):
    """Delete a community post owned by the current user."""
    post = get_object_or_404(CommunityPost, pk=pk, user=request.user)
    post.delete()
    if request.headers.get("HX-Request"):
        return HttpResponse("")
    messages.success(request, "Запись удалена")
    return redirect(request.META.get("HTTP_REFERER", "users:community_profile"))


@login_required
def community_post_edit(request, pk):
    """Edit a community post owned by the current user."""
    post = get_object_or_404(CommunityPost, pk=pk, user=request.user)
    if request.method == "POST":
        form = CommunityPostForm(request.POST, request.FILES, instance=post)
        if form.is_valid():
            post = form.save(commit=False)
            post.is_published = False
            post.save()
            messages.success(
                request,
                "Изменения отправлены на модерацию. Запись появится после проверки администратором.",
            )
            return redirect("users:community_profile")
    else:
        form = CommunityPostForm(instance=post)
    return render(request, "pages/community_edit.html", {"form": form, "post": post})


@require_POST
def community_post_like_toggle(request, pk):
    """Toggle a like on a community post. Self-likes are rejected."""
    if not request.user.is_authenticated:
        return JsonResponse({"error": "login_required", "redirect": "/login/?next=/community/"}, status=401)
    post = get_object_or_404(CommunityPost, pk=pk, is_published=True)
    if post.user_id == request.user.id:
        return JsonResponse({"error": "self_like_forbidden"}, status=403)
    add = request.POST.get("add", "true").lower() in ("true", "1", "yes")
    if add:
        CommunityPostLike.objects.get_or_create(post=post, user=request.user)
    else:
        CommunityPostLike.objects.filter(post=post, user=request.user).delete()
    like_count = post.likes.count()
    return JsonResponse({"ok": True, "post_id": post.pk, "liked": add, "like_count": like_count})


def _community_action_login_required(request):
    if not request.user.is_authenticated:
        return JsonResponse({"error": "login_required", "redirect": "/login/?next=/community/"}, status=401)


@require_POST
def community_post_comment_create(request, pk):
    denied = _community_action_login_required(request)
    if denied:
        return denied
    if request.user.is_banned_now:
        return JsonResponse({"error": "Вы забанены"}, status=403)
    post = get_object_or_404(CommunityPost, pk=pk, is_published=True)
    text = request.POST.get("text", "").strip()
    if not text:
        return JsonResponse({"error": "empty_comment"}, status=400)
    parent = None
    parent_id = request.POST.get("parent_id")
    if parent_id:
        parent = get_object_or_404(
            CommunityPostComment,
            pk=parent_id,
            post=post,
            is_approved=True,
        )
    comment = CommunityPostComment.objects.create(
        post=post,
        user=request.user,
        parent=parent,
        text=text[:1000],
        is_approved=False,
    )

    recipient = post.user if parent is None else parent.user
    if parent is not None:
        requested_user_id = request.POST.get("reply_to_user_id")
        if requested_user_id and requested_user_id.isdigit():
            requested_user_id = int(requested_user_id)
            allowed = requested_user_id == parent.user_id or parent.replies.filter(user_id=requested_user_id).exists()
            if allowed:
                from apps.users.models import User
                recipient = User.objects.filter(pk=requested_user_id, is_active=True).first() or recipient
    if comment.is_approved and recipient and recipient.pk != request.user.pk:
        from apps.users.models import UserNotification
        from apps.users.notifications import create_notification
        actor_name = request.user.get_full_name() or request.user.email
        create_notification(
            user=recipient,
            actor=request.user,
            title="Новый ответ в Сообществе" if parent else "Новый комментарий к вашей записи",
            body=f"{actor_name}: {comment.text}",
            url=f"/community/#comment-{comment.pk}",
            kind=UserNotification.KIND_REPLY,
        )
    return JsonResponse({
        "ok": True,
        "pending_moderation": True,
        "count": post.comments.filter(is_approved=True).count(),
        "message": "Ваш комментарий отправлен на модерацию. Он появится после проверки администратором.",
    })


@require_POST
def review_comment_create(request, pk):
    if not request.user.is_authenticated:
        return JsonResponse({"error": "login_required", "redirect": "/login/?next=/reviews/"}, status=401)
    if request.user.is_banned_now:
        return JsonResponse({"error": "Вы забанены"}, status=403)
    review = get_object_or_404(Review, pk=pk, is_approved=True)
    text = request.POST.get("text", "").strip()
    if not text:
        return JsonResponse({"error": "empty_comment"}, status=400)
    parent = None
    parent_id = request.POST.get("parent_id")
    if parent_id:
        parent = get_object_or_404(
            ReviewComment,
            pk=parent_id,
            review=review,
            is_approved=True,
        )
    comment = ReviewComment.objects.create(
        review=review,
        user=request.user,
        parent=parent,
        text=text[:1000],
        is_approved=False,
    )

    recipient = review.user if parent is None else parent.user
    if parent is not None:
        requested_user_id = request.POST.get("reply_to_user_id")
        if requested_user_id and requested_user_id.isdigit():
            requested_user_id = int(requested_user_id)
            allowed = requested_user_id == parent.user_id or parent.replies.filter(user_id=requested_user_id).exists()
            if allowed:
                from apps.users.models import User
                recipient = User.objects.filter(pk=requested_user_id, is_active=True).first() or recipient
    if comment.is_approved and recipient and recipient.pk != request.user.pk:
        from apps.users.models import UserNotification
        from apps.users.notifications import create_notification
        actor_name = request.user.get_full_name() or request.user.email
        create_notification(
            user=recipient,
            actor=request.user,
            title="Новый ответ на комментарий" if parent else "Новый комментарий к вашему отзыву",
            body=f"{actor_name}: {comment.text}",
            url=f"/reviews/#review-{review.pk}",
            kind=UserNotification.KIND_REPLY,
        )
    return JsonResponse({
        "ok": True,
        "pending_moderation": True,
        "message": "Ваш комментарий отправлен на модерацию. Он появится после проверки администратором.",
    })


@login_required
@require_POST
def reviews_create(request):
    import json
    from apps.catalog.models import Review, Product

    if request.user.is_banned_now:
        return JsonResponse({"error": "Вы забанены"}, status=403)

    rating = int(request.POST.get("rating", 0))
    delivery_rating = request.POST.get("delivery_rating")
    text = request.POST.get("text", "")
    delivery_text = request.POST.get("delivery_text", "")
    delivery_operator = request.POST.get("delivery_operator", "")

    errors = {}
    if rating < 1 or rating > 5:
        errors["rating"] = "Рейтинг магазина от 1 до 5"
    if not text.strip():
        errors["text"] = "Напишите отзыв"

    if delivery_rating:
        delivery_rating = int(delivery_rating)
        if delivery_rating < 1 or delivery_rating > 5:
            errors["delivery_rating"] = "Рейтинг доставки от 1 до 5"
    else:
        delivery_rating = None

    if errors:
        return JsonResponse({"success": False, "errors": errors})

    product = None
    product_id = request.POST.get("product_id")
    if product_id:
        try:
            product = Product.objects.get(pk=int(product_id), is_active=True)
        except (Product.DoesNotExist, ValueError, TypeError):
            product = None

    review = Review.objects.create(
        product=product,
        user=request.user,
        rating=rating,
        delivery_rating=delivery_rating,
        text=text.strip(),
        delivery_text=delivery_text.strip(),
        delivery_operator=delivery_operator.strip(),
        status=Review.STATUS_NEW,
    )

    return JsonResponse({
        "success": True,
        "pending_moderation": True,
        "review_id": review.pk,
        "message": "Ваш отзыв отправлен на модерацию. Он появится после проверки администратором.",
    })
