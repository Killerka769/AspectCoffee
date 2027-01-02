from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.conf import settings
from django.contrib.auth import login as auth_login
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError
from django.urls import reverse
from .cart_service import CartService
from .checkout_service import CheckoutService
from django.http import HttpResponse
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST
from .models import Cart, Order
from apps.catalog.models import SiteSettings
from apps.users.models import Address, User
from apps.users.phone_confirmation import normalize_phone, phone_owner


def _phone_digits(value):
    return "".join(ch for ch in (value or "") if ch.isdigit())


def _registered_checkout_users(email, phone):
    """Return matching account(s) without trusting formatting of stored phones."""
    matches = {}
    if email:
        for user in User.objects.filter(email__iexact=email):
            matches[user.pk] = user

    phone_digits = _phone_digits(phone)
    if phone_digits:
        for user in User.objects.exclude(phone="").only(
            "pk", "email", "phone", "password", "is_active"
        ):
            if _phone_digits(user.phone) == phone_digits:
                matches[user.pk] = user
    return list(matches.values())


def _validate_checkout_password(password, password_repeat):
    if password != password_repeat:
        raise ValueError("Пароли не совпадают")
    if len(password) < 8:
        raise ValueError("Пароль должен содержать минимум 8 символов")
    if not any(ch.isalpha() for ch in password) or not any(ch.isdigit() for ch in password):
        raise ValueError("Пароль должен содержать буквы и цифры")
    if password.lower() in {
        "password",
        "password1",
        "12345678",
        "qwertyui",
        "qwerty123",
        "11111111",
    }:
        raise ValueError("Сделайте пароль сложнее")


def _remember_checkout_order(request, order_id):
    order_ids = request.session.get("checkout_order_ids", [])
    order_ids = [int(value) for value in order_ids if str(value).isdigit()]
    if order_id not in order_ids:
        order_ids.append(order_id)
    request.session["checkout_order_ids"] = order_ids[-10:]


def _can_view_checkout_order(request, order):
    if order.user_id:
        return request.user.is_authenticated and request.user.pk == order.user_id
    return order.pk in request.session.get("checkout_order_ids", [])


@require_POST
def checkout_account_status(request):
    """Tell checkout whether entered contacts belong to an existing account.

    The final decision is always repeated in ``basket_view``.  This endpoint is
    only an early UI hint, so a stale or interrupted request cannot bypass the
    server-side protection against guest orders for registered contacts.
    """
    if request.user.is_authenticated:
        return JsonResponse({
            "exists": False,
            "conflict": False,
            "has_phone": False,
            "password_login_available": False,
        })

    email = (request.POST.get("email") or "").strip()
    phone = (request.POST.get("phone") or "").strip()
    matches = _registered_checkout_users(email, phone)
    email_user = User.objects.filter(email__iexact=email).first() if email else None
    return JsonResponse({
        "exists": bool(matches),
        "conflict": len(matches) > 1,
        "has_phone": bool(email_user and email_user.phone),
        "password_login_available": bool(
            email_user and email_user.has_usable_password()
        ),
    })

def basket_view(request):
    site_settings = SiteSettings.load()
    from apps.orders.recurring import recurring_payments_enabled

    recurring_enabled = recurring_payments_enabled()
    cod_enabled = settings.PAYMENT_COD_ENABLED
    enabled_delivery_types = site_settings.enabled_delivery_types()
    default_delivery_type = site_settings.default_delivery_type()
    cart_service = CartService(request)
    if request.GET.get("remove_promo"):
        cart_service.remove_promo()
        messages.success(request, "Промо-код удалён")
    cart = cart_service.get_cart()

    # Handle bulk delete selected items
    if request.method == "POST" and request.POST.get("action") == "delete_selected":
        selected_ids = request.POST.getlist("selected_items")
        for variant_id in selected_ids:
            cart_service.remove(variant_id)
        messages.success(request, "Выбранные товары удалены из корзины")
        return redirect("orders:basket")

    # Handle order placement (checkout)
    if request.method == "POST" and request.POST.get("action") == "checkout":
        if not cart or cart.total_items == 0:
            return redirect("orders:basket")
        checkout = CheckoutService(request)
        try:
            # Prefer non-empty values across desktop/mobile duplicate form fields.
            def _post_first(*names):
                values = [(request.POST.get(name) or "").strip() for name in names]
                nonempty = [value for value in values if value]
                return max(nonempty, key=len) if nonempty else ""

            full_name = _post_first("full_name", "full_name_m")
            first_name = (request.POST.get("first_name") or "").strip()
            last_name = (request.POST.get("last_name") or "").strip()
            if full_name and not first_name:
                parts = full_name.split(None, 1)
                first_name = parts[0]
                if len(parts) > 1:
                    last_name = parts[1]

            email = (request.POST.get("email", "") or request.POST.get("email_m", "")).strip()
            submitted_phone = _post_first("phone", "phone_m")
            phone_code = (request.POST.get("phone_code") or "+7").strip() or "+7"
            existing_email_user = None
            if not request.user.is_authenticated and email:
                existing_email_user = User.objects.filter(
                    email__iexact=email
                ).first()

            if existing_email_user and existing_email_user.phone:
                # The account password is checked below before this stored value
                # can be used for the order or login.
                phone = existing_email_user.phone
            elif request.user.is_authenticated and not submitted_phone:
                phone = request.user.phone
            else:
                phone = normalize_phone(submitted_phone, phone_code)

            if not phone:
                raise ValueError("Укажите корректный телефон")
            city = (request.POST.get("city", "") or request.POST.get("city_m", "")).strip()
            street = (request.POST.get("street", "") or request.POST.get("street_m", "")).strip()
            apartment = (request.POST.get("apartment", "") or request.POST.get("apt_m", "")).strip()
            house = (request.POST.get("house", "") or request.POST.get("house_m", "")).strip()
            postal_code = (request.POST.get("postal_code", "") or request.POST.get("postal_code_m", "")).strip()
            is_address_main = request.POST.get("is_address_main") == "on"
            selected_address_id = request.POST.get("selected_address_id", "")
            if not request.user.is_authenticated:
                selected_address_id = ""
            if (
                request.user.is_authenticated
                and selected_address_id
                and selected_address_id != "null"
                and selected_address_id.isdigit()
            ):
                try:
                    addr = Address.objects.get(id=selected_address_id, user=request.user)
                    if not city:
                        city = addr.city
                    if not street:
                        street = addr.street
                    if not apartment:
                        apartment = addr.apartment
                    if not house and hasattr(addr, "house"):
                        house = addr.house or ""
                    if not postal_code and hasattr(addr, "postal_code"):
                        postal_code = addr.postal_code or ""
                except Address.DoesNotExist:
                    pass
            delivery_type = request.POST.get("delivery_type", default_delivery_type)
            payment_method = request.POST.get("payment_method", "card")
            repeat_requested = request.POST.get("repeat_order") == "on"
            try:
                repeat_weeks = int(request.POST.get("repeat_weeks", "1"))
            except (TypeError, ValueError):
                repeat_weeks = 1
            repeat_weeks = max(1, min(repeat_weeks, 12))

            if not request.POST.get("agree_terms"):
                raise ValueError("Подтвердите согласие с условиями обработки данных, пользовательского соглашения и оферты")
            if not request.POST.get("pd_consent"):
                raise ValueError("Подтвердите согласие на обработку персональных данных")

            saved_card = None
            saved_card_id = (request.POST.get("saved_card_id") or "").strip()
            if saved_card_id and payment_method == Order.PAYMENT_CARD:
                if not request.user.is_authenticated:
                    raise ValueError("Для оплаты сохранённой картой войдите в аккаунт")
                from apps.users.models import SavedCard
                saved_card = SavedCard.objects.filter(user=request.user, payment_method_id=saved_card_id).first()
                if saved_card is None:
                    raise ValueError("Выбранная карта недоступна. Обновите страницу и попробуйте снова.")
            if not first_name.strip():
                raise ValueError("Укажите имя и фамилию")
            try:
                validate_email(email)
            except ValidationError:
                raise ValueError("Укажите корректную электронную почту")
            if delivery_type not in enabled_delivery_types:
                raise ValueError("Выбранный способ доставки сейчас недоступен")
            if payment_method == Order.PAYMENT_COD and not cod_enabled:
                raise ValueError("Оплата при получении недоступна")
            if payment_method not in dict(Order.PAYMENT_CHOICES):
                raise ValueError("Выберите способ оплаты")
            if repeat_requested and payment_method != Order.PAYMENT_CARD:
                raise ValueError("Автоповтор доступен только при оплате картой на сайте")
            if repeat_requested and not recurring_enabled:
                raise ValueError("Автоповтор заказов временно отключён администратором")

            if request.user.is_authenticated:
                if User.objects.filter(email__iexact=email).exclude(pk=request.user.pk).exists():
                    raise ValueError("Эта электронная почта уже используется другой учётной записью")
                phone_matches = [
                    user for user in _registered_checkout_users("", phone)
                    if user.pk != request.user.pk
                ]
                if phone_matches:
                    raise ValueError("Этот номер телефона уже используется другой учётной записью")

            cdek_types = (Order.DELIVERY_CDEK_PVZ, Order.DELIVERY_CDEK_DOOR)
            if delivery_type not in (Order.DELIVERY_PICKUP, *cdek_types) and not selected_address_id:
                if not city:
                    raise ValueError("Укажите город")
                if not street:
                    raise ValueError("Укажите улицу")
                if not house:
                    raise ValueError("Укажите номер дома")
                if not postal_code:
                    raise ValueError("Укажите индекс")
            if delivery_type == Order.DELIVERY_CDEK_PVZ and not request.POST.get("cdek_pvz_code"):
                raise ValueError("Выберите пункт выдачи СДЭК")
            cdek_city_code = (request.POST.get("cdek_city_code") or "").strip()
            cdek_city_name = (request.POST.get("cdek_city_name") or "").strip()
            if delivery_type in cdek_types:
                if not cdek_city_code or not cdek_city_name:
                    raise ValueError("Выберите город из списка СДЭК")
                city = cdek_city_name
                street = (request.POST.get("cdek_street") or street).strip()
                house = (request.POST.get("cdek_house") or house).strip()
                apartment = (request.POST.get("cdek_apartment") or apartment).strip()
                postal_code = (request.POST.get("cdek_postal_code") or postal_code).strip()
            if delivery_type == Order.DELIVERY_CDEK_DOOR:
                if not street:
                    raise ValueError("Укажите улицу для доставки СДЭК")
                if not house:
                    raise ValueError("Укажите номер дома для доставки СДЭК")
                if not postal_code:
                    raise ValueError("Укажите индекс для доставки СДЭК")

            order_user = request.user if request.user.is_authenticated else None
            login_after_order = None
            if not request.user.is_authenticated:
                registered_users = _registered_checkout_users(email, phone)
                register_account = request.POST.get("register_account") == "on"
                reg_pwd = request.POST.get("reg_password", "")
                reg_pwd2 = request.POST.get("reg_password2", "")

                if registered_users:
                    if len(registered_users) > 1:
                        raise ValueError(
                            "Почта и телефон принадлежат разным аккаунтам. "
                            "Войдите в аккаунт и повторите оформление заказа"
                        )
                    if not register_account:
                        raise ValueError(
                            "Аккаунт с этой почтой или телефоном уже существует. "
                            "Отметьте «Войти в существующий аккаунт» и введите пароль"
                        )
                    if not reg_pwd:
                        raise ValueError("Введите пароль от существующего аккаунта")
                    if not registered_users[0].check_password(reg_pwd):
                        raise ValueError("Неверный пароль от существующего аккаунта")
                    order_user = registered_users[0]
                    login_after_order = registered_users[0]
                    if order_user.is_banned_now:
                        raise ValueError(order_user.ban_message())
                    if not order_user.phone:
                        owner = phone_owner(phone, exclude_user_id=order_user.pk)
                        if owner:
                            raise ValueError(
                                "Этот номер уже используется другой учётной записью"
                            )
                        order_user.phone = phone
                        order_user.phone_confirmed = True
                        order_user.save(
                            update_fields=["phone", "phone_confirmed"]
                        )
                elif register_account:
                    _validate_checkout_password(reg_pwd, reg_pwd2)
                    try:
                        new_user = User.objects.create_user(
                            email=email,
                            password=reg_pwd,
                            first_name=first_name,
                            last_name=last_name,
                            phone=phone,
                            phone_confirmed=True,
                        )
                    except IntegrityError as exc:
                        raise ValueError(
                            "Аккаунт с этой почтой или телефоном уже существует. "
                            "Обновите страницу и войдите в него"
                        ) from exc
                    order_user = new_user
                    login_after_order = new_user

            if repeat_requested and order_user is None:
                raise ValueError(
                    "Для автоповтора войдите в аккаунт или зарегистрируйтесь при оформлении"
                )

            cdek_delivery_cost = request.POST.get("cdek_delivery_cost", "0")
            if delivery_type in cdek_types:
                from apps.delivery.cdek import CDEKClient

                total_weight = 0
                for item in cart.items.select_related("variant"):
                    item_weight = item.variant.weight if item.variant and item.variant.weight else 300
                    total_weight += int(item_weight) * item.qty
                cdek_result = CDEKClient().calc_delivery_cost(
                    to_city_code=int(cdek_city_code),
                    weight_grams=max(total_weight, 100),
                    delivery_type=delivery_type,
                    to_address=f"{street}, д. {house}" if street and house else street,
                    to_postal_code=postal_code or None,
                )
                if "error" in cdek_result:
                    reason = str(cdek_result["error"])
                    if "не настроен" in reason.lower() or "not configured" in reason.lower():
                        raise ValueError(
                            "СДЭК не настроен. Нужны тестовые ключи и CDEK_TEST_MODE, затем перезапуск сайта."
                        )
                    raise ValueError("СДЭК не смог рассчитать доставку: " + reason)
                cdek_delivery_cost = cdek_result["cost"]

            other_recipient = request.POST.get("other_recipient") == "on"
            recipient_name = request.POST.get("recipient_name", "").strip()
            recipient_phone = request.POST.get("recipient_phone", "").strip()
            if other_recipient:
                if not recipient_name:
                    raise ValueError("Укажите имя другого получателя")
                recipient_digits = "".join(ch for ch in recipient_phone if ch.isdigit())
                if len(recipient_digits) < 7:
                    raise ValueError("Укажите корректный телефон другого получателя")
                recipient_code = request.POST.get("recipient_phone_code", "+7").strip() or "+7"
                recipient_code_digits = "".join(ch for ch in recipient_code if ch.isdigit())
                if recipient_digits.startswith(recipient_code_digits):
                    recipient_phone = f"{recipient_code}{recipient_digits[len(recipient_code_digits):]}"
                else:
                    recipient_phone = f"{recipient_code}{recipient_digits}"
            else:
                recipient_name = ""
                recipient_phone = ""

            data = {
                "delivery_type": delivery_type,
                "payment_method": payment_method,
                "use_balance": request.POST.get("use_balance") in ("1", "on", "true"),
                "first_name": first_name.strip(),
                "last_name": last_name.strip(),
                "phone": phone,
                "email": email,
                "city": city,
                "street": street,
                "house": house,
                "postal_code": postal_code,
                "apartment": apartment,
                "comment": request.POST.get("comment", ""),
                "cdek_pvz_code": request.POST.get("cdek_pvz_code", ""),
                "cdek_pvz_address": request.POST.get("cdek_pvz_address", ""),
                "cdek_city_code": cdek_city_code,
                "cdek_delivery_cost": cdek_delivery_cost,
                "phone_code": request.POST.get("phone_code", "+7"),
                "is_organization": request.POST.get("is_organization", ""),
                "org_name": request.POST.get("org_name", ""),
                "org_inn": request.POST.get("org_inn", ""),
                "recipient_name": recipient_name,
                "recipient_phone": recipient_phone,
            }
            if order_user is not None and order_user.is_banned_now:
                raise ValueError(order_user.ban_message())

            if order_user is not None:
                from apps.partners.services import attribute_user
                attribute_user(order_user, request=request)

            order = checkout.place_order(data, order_user=order_user)
            _remember_checkout_order(request, order.pk)

            from apps.partners.services import create_order_commission
            create_order_commission(order, request=request)

            # Фиксируем факт согласия на обработку персональных данных (152-ФЗ).
            from django.utils import timezone

            order.consent_given_at = timezone.now()
            order.consent_ip = (request.META.get("HTTP_X_REAL_IP") or request.META.get("REMOTE_ADDR") or "").strip() or None
            order.consent_version = settings.PD_CONSENT_VERSION
            order.save(update_fields=["consent_given_at", "consent_ip", "consent_version"])

            recurring_plan = None
            if repeat_requested:
                from apps.orders.models import RecurringOrder

                recurring_plan = RecurringOrder.objects.create(
                    source_order=order,
                    user=order_user,
                    interval_weeks=repeat_weeks,
                )

            if login_after_order is not None:
                auth_login(
                    request,
                    login_after_order,
                    backend="django.contrib.auth.backends.ModelBackend",
                )

            if order.payment_method in (Order.PAYMENT_CARD, Order.PAYMENT_SBP):
                messages.info(request, f"Заказ #{order.pk} создан и ожидает оплаты")
            else:
                messages.success(request, f"Заказ #{order.pk} успешно оформлен!")

            try:
                from apps.orders.tasks import send_order_confirmation
                send_order_confirmation.delay(
                    order.id,
                    order.payment_method in (Order.PAYMENT_CARD, Order.PAYMENT_SBP),
                )
            except Exception as exc:
                import logging as _email_log
                _email_log.getLogger(__name__).error(f"Order confirmation email queue error for order {order.id}: {exc}")

            try:
                from apps.orders.tasks import send_admin_order_notification
                send_admin_order_notification.delay(order.id)
            except Exception as exc:
                import logging as _email_log
                _email_log.getLogger(__name__).error(f"Admin order notification queue error for order {order.id}: {exc}")

            if request.user.is_authenticated:
                org_name_val = data.get("org_name", "").strip()
                org_inn_val = data.get("org_inn", "").strip()
                is_org = data.get("is_organization") == "on" or data.get("is_organization") is True
                if is_org and (org_name_val or org_inn_val):
                    from apps.users.models import User as ProfileUser
                    user_profile = ProfileUser.objects.get(pk=request.user.pk)
                    changed = False
                    if org_name_val:
                        user_profile.company_name = org_name_val
                        changed = True
                    if org_inn_val:
                        user_profile.company_inn = org_inn_val
                        changed = True
                    if changed:
                        user_profile.save(update_fields=["company_name", "company_inn"])
                if city and street and not selected_address_id:
                    if is_address_main:
                        Address.objects.filter(user=request.user, is_default=True).update(is_default=False)
                    addr_obj, _ = Address.objects.update_or_create(
                        user=request.user,
                        city=city,
                        street=street,
                        defaults={
                            "house": house,
                            "apartment": apartment,
                            "postal_code": postal_code,
                            "is_default": is_address_main,
                        }
                    )

            # For COD (cash on delivery) + CDEK: create waybill immediately
            if order.payment_method == "cod" and order.delivery_type in ["cdek_pvz", "cdek_door"]:
                from apps.orders.tasks import create_cdek_waybill
                try:
                    create_cdek_waybill.delay(order.id)
                except Exception as exc:
                    import logging as _cdek_log
                    _cdek_log.getLogger(__name__).error(f"CDEK waybill queue error for order {order.id}: {exc}")

            if order.payment_method in ["card", "sbp"]:
                from apps.payments.gateway import credentials_configured, create_order_redirect_payment

                if credentials_configured():
                    return_url = request.build_absolute_uri(reverse("orders:order_success", args=[order.id]))

                    if saved_card is not None:
                        # Оплата сохранённой картой (принадлежность уже проверена выше).
                        from apps.payments.gateway import create_saved_card_payment

                        payment, remote = create_saved_card_payment(order, saved_card.payment_method_id, return_url)

                        if getattr(remote, "status", "") == "succeeded":
                            from apps.payments.models import Payment

                            payment.status = Payment.STATUS_SUCCEEDED
                            payment.save(update_fields=["status", "updated_at"])
                            order.payment_status = Order.PAYMENT_STATUS_PAID
                            order.status = Order.STATUS_PAID
                            order.payment_id = remote.id
                            order.save(update_fields=["payment_status", "status", "payment_id"])
                            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                                from django.http import JsonResponse
                                return JsonResponse({"redirect_url": return_url})
                            return redirect(return_url)

                        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                            from django.http import JsonResponse
                            return JsonResponse({"redirect_url": payment.confirmation_url})
                        return redirect(payment.confirmation_url)

                    payment = create_order_redirect_payment(
                        order,
                        return_url,
                        save_payment_method=recurring_plan is not None,
                    )
                    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                        from django.http import JsonResponse
                        return JsonResponse({"redirect_url": payment.confirmation_url})
                    return redirect(payment.confirmation_url)

            success_url = reverse("orders:order_success", args=[order.pk])
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                from django.http import JsonResponse
                return JsonResponse({"redirect_url": success_url})
            return redirect(success_url)
        except ValueError as e:
            import logging as _log
            _log.getLogger(__name__).error(f"CHECKOUT ValueError: {e}")
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                from django.http import JsonResponse
                return JsonResponse({"error": str(e)}, status=400)
            messages.error(request, str(e))
        except Exception as e:
            import logging, traceback
            logging.getLogger(__name__).error(f"CHECKOUT Exception: {e}\n{traceback.format_exc()}")
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                from django.http import JsonResponse
                return JsonResponse({"error": "Произошла ошибка при оформлении заказа"}, status=500)
            messages.error(request, "Произошла ошибка при оформлении заказа")

    addresses = []
    if request.user.is_authenticated:
        addresses = request.user.addresses.all()
    saved_cards = []
    default_saved_card = False
    if request.user.is_authenticated:
        from apps.users.models import SavedCard
        saved_cards = list(SavedCard.objects.filter(user=request.user).order_by("-is_default", "-created_at"))
        default_saved_card = bool(saved_cards and saved_cards[0].is_default)
    # Calculate total cart weight for CDEK delivery cost estimation
    total_weight = 0
    if cart:
        for item in cart.items.select_related("variant"):
            w = item.variant.weight if item.variant and item.variant.weight else 300
            total_weight += int(w) * item.qty
    total_weight = max(total_weight, 100)
    return render(request, "orders/basket.html", {
        "cart": cart,
        "addresses": addresses,
        "saved_cards": saved_cards,
        "default_saved_card": default_saved_card,
        "total_weight": total_weight,
        "default_delivery_type": default_delivery_type,
        "recurring_payments_enabled": recurring_enabled,
        "cod_enabled": cod_enabled,
    })



def edit_address(request, address_id):
    import json
    from django.http import JsonResponse
    from apps.users.models import Address
    if request.method != "POST":
        return JsonResponse({"ok": False}, status=405)
    try:
        addr = Address.objects.get(id=address_id, user=request.user)
    except Address.DoesNotExist:
        return JsonResponse({"ok": False}, status=404)
    addr.label = request.POST.get("label", addr.label)
    addr.city = request.POST.get("city", addr.city)
    addr.street = request.POST.get("street", addr.street)
    addr.house = request.POST.get("house", addr.house)
    addr.apartment = request.POST.get("apartment", addr.apartment)
    addr.postal_code = request.POST.get("postal_code", addr.postal_code)
    addr.is_default = request.POST.get("is_default") == "true"
    addr.save()
    return JsonResponse({"ok": True})


def delete_address(request, address_id):
    from django.http import JsonResponse
    from apps.users.models import Address
    if request.method != "POST":
        return JsonResponse({"ok": False}, status=405)
    try:
        addr = Address.objects.get(id=address_id, user=request.user)
        addr.delete()
    except Address.DoesNotExist:
        pass
    return JsonResponse({"ok": True})


def cart_badge(request):
    cart_service = CartService(request)
    cart = cart_service.get_cart()
    return render(request, "orders/partials/cart_badge.html", {"cart": cart})


def compare_badge(request):
    ids = request.session.get("compare_ids", [])
    count = len(ids) if isinstance(ids, list) else 0
    return render(request, "orders/partials/compare_badge.html", {"compare_count": count})


def wishlist_badge(request):
    from .models import Wishlist
    if request.user.is_authenticated:
        count = Wishlist.objects.filter(user=request.user).count()
    else:
        ids = request.session.get("wishlist_ids", [])
        count = len(ids)
    return render(request, "orders/partials/wishlist_badge.html", {"wishlist_count": count})

def mini_cart(request):
    import time
    time.sleep(0.1)  # tiny simulated network delay for realism if needed, maybe not
    cart_service = CartService(request)
    cart = cart_service.get_cart()
    return render(request, "orders/partials/mini_cart.html", {"cart": cart})

def add_to_cart(request):
    if request.method == "POST":
        import json
        data = json.loads(request.body) if request.content_type == "application/json" else request.POST
        variant_id = data.get("variant_id")
        qty = int(data.get("qty", 1))
        if variant_id:
            cart_service = CartService(request)
            cart_service.add(variant_id, qty)  # FIX: actually add item to cart
            if getattr(request, "htmx", False):
                response = HttpResponse(status=204)
                response["HX-Trigger"] = "cartUpdated"
                return response
            if request.content_type == "application/json":
                from django.http import JsonResponse
                cart = cart_service.get_cart()
                return JsonResponse({
                    "ok": True,
                    "total_items": cart.total_items,
                    "total": str(cart.total),
                    "subtotal": str(cart.subtotal),
                })
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                from django.http import JsonResponse
                cart = cart_service.get_cart()
                return JsonResponse({
                    "ok": True,
                    "total_items": cart.total_items,
                    "total": str(cart.total),
                    "subtotal": str(cart.subtotal),
                })
            messages.success(request, "Товар добавлен в корзину")
    return redirect(request.META.get("HTTP_REFERER", "/catalog/"))

def update_cart(request, variant_id):
    if request.method in ["POST", "PATCH"]:
        import json
        if request.content_type == "application/json":
            data = json.loads(request.body)
            qty = int(data.get("qty", 0))
        else:
            qty = int(request.POST.get("qty", 0))
        cart_service = CartService(request)
        cart_service.update(variant_id, qty)
        if getattr(request, "htmx", False):
            response = HttpResponse(status=204)
            response["HX-Trigger"] = "cartUpdated"
            return response
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            from django.http import JsonResponse
            cart = cart_service.get_cart()
            item_total = None
            item_qty = None
            if cart:
                for item in cart.items.all():
                    if item.variant_id == int(variant_id):
                        item_total = str(item.total_price)
                        item_qty = item.qty
                        break
            return JsonResponse({
                "ok": True,
                "total_items": cart.total_items if cart else 0,
                "total": str(cart.total) if cart else "0",
                "subtotal": str(cart.subtotal) if cart else "0",
                "item_total": item_total,
                "item_qty": item_qty,
            })
    return redirect("orders:basket")

def remove_from_cart(request, variant_id):
    if request.method in ["POST", "DELETE"]:
        cart_service = CartService(request)
        cart_service.remove(variant_id)
        if getattr(request, "htmx", False):
            response = HttpResponse(status=200)
            response["HX-Trigger"] = "cartUpdated"
            return response
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            from django.http import JsonResponse
            cart = cart_service.get_cart()
            return JsonResponse({
                "ok": True,
                "total_items": cart.total_items if cart else 0,
                "total": str(cart.total) if cart else "0",
                "subtotal": str(cart.subtotal) if cart else "0",
                "unique_count": cart.items.count() if cart else 0,
            })
    return redirect("orders:basket")

def apply_promo(request):
    if request.method == "POST":
        code = request.POST.get("code", "")
        next_url = request.POST.get("next", "")
        cart_service = CartService(request)
        success, msg = cart_service.apply_promo(code)

        promo = None
        if success:
            from apps.orders.models import PromoCode
            promo = PromoCode.objects.filter(code__iexact=code, is_active=True).first()

        if request.headers.get("HX-Request"):
            response = HttpResponse(msg)
        else:
            if not success:
                messages.error(request, msg)
            else:
                messages.success(request, msg)
            response = redirect(next_url) if next_url else redirect("orders:basket")

        if success and promo:
            from apps.partners.services import bind_promocode_partner
            bind_promocode_partner(request, response, promo_code=promo)
        return response
    return redirect("orders:basket")

def order_success(request, order_id):
    order = get_object_or_404(Order, pk=order_id)
    if not _can_view_checkout_order(request, order):
        return redirect("catalog:index")
    # return_url is not proof of payment. Status changes only after a verified
    # payment.succeeded webhook (or the background reconciler).
    from apps.payments.services import order_payment_context

    context = {"order": order, **order_payment_context(order)}
    return render(request, "orders/success.html", context)


@require_GET
def order_payment_status(request, order_id):
    """Read-only status for the return page. Does not mark the order paid."""
    order = get_object_or_404(Order, pk=order_id)
    if not _can_view_checkout_order(request, order):
        return JsonResponse({"status": "forbidden"}, status=403)
    from apps.payments.services import order_payment_context

    state = order_payment_context(order)
    if order.payment_status == Order.PAYMENT_STATUS_PAID:
        ui_status = "paid"
    elif state["payment_failed"] or state["payment_expired"]:
        ui_status = "canceled"
    else:
        ui_status = "pending"
    return JsonResponse({
        "status": ui_status,
        "payment_status": order.payment_status,
        "order_status": order.status,
    })


@require_GET
def resume_order_payment(request, order_id):
    order = get_object_or_404(Order, pk=order_id)
    if not _can_view_checkout_order(request, order):
        return redirect("catalog:index")

    if order.payment_method not in (Order.PAYMENT_CARD, Order.PAYMENT_SBP):
        messages.info(request, "Для этого заказа онлайн-оплата не требуется")
        return redirect("orders:order_success", order_id=order.pk)

    try:
        payment = order.payment
    except Exception:
        messages.error(request, "Платёж для заказа не найден")
        return redirect("orders:order_success", order_id=order.pk)

    if payment.yookassa_id:
        try:
            from apps.payments.services import sync_payment_from_yookassa

            sync_payment_from_yookassa(payment)
            order.refresh_from_db()
        except Exception:
            import logging

            logging.getLogger(__name__).exception(
                "Could not reconcile resumed payment for order #%s", order.pk
            )

    from apps.payments.services import order_payment_context

    payment_state = order_payment_context(order)
    if order.payment_status == Order.PAYMENT_STATUS_PAID:
        return redirect("orders:order_success", order_id=order.pk)
    if payment_state["payment_can_resume"]:
        return redirect(payment_state["payment"].confirmation_url)

    if payment_state["payment_expired"]:
        messages.error(request, "Время оплаты истекло. Заказ не был оплачен")
    else:
        messages.error(request, "Вернуться к оплате сейчас невозможно")
    return redirect("orders:order_success", order_id=order.pk)

def cart_data_json(request):
    from django.http import JsonResponse
    cart_service = CartService(request)
    cart = cart_service.get_cart()
    data = {}
    if cart:
        for item in cart.items.select_related("variant"):
            data[str(item.variant_id)] = item.qty
    return JsonResponse(data)
