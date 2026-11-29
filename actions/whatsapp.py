"""
WhatsApp reliability module:
- Draft / Send ayrımı
- Duplicate send koruması
- Yapılandırılmış ToolOutcome
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
import unicodedata
import urllib.parse
import webbrowser
from pathlib import Path

from core.tool_outcome import outcome_failure, outcome_success
from memory.contact_memory import find_contacts, mark_contact_used, upsert_contact
from memory.memory_manager import load_memory, update_memory
from memory.operation_guard import begin_operation, finish_operation

try:
	import pyperclip
	HAS_PYPERCLIP = True
except Exception:
	HAS_PYPERCLIP = False

try:
	import pyautogui
	HAS_PYAUTOGUI = True
except Exception:
	HAS_PYAUTOGUI = False

try:
	import pytesseract
	HAS_PYTESSERACT = True
except Exception:
	HAS_PYTESSERACT = False


DESKTOP_LOAD_DELAY = 4.5
WEB_LOAD_DELAY = 6.5
BASE_DIR = Path(__file__).resolve().parent.parent
PHONEBOOK_FILE = BASE_DIR / "memory" / "phone_book.json"


def _normalize_phone(phone_number: str) -> str:
	digits = re.sub(r"\D+", "", phone_number or "")
	if len(digits) == 11 and digits.startswith("0"):
		digits = "90" + digits[1:]
	elif len(digits) == 10:
		digits = "90" + digits
	if len(digits) < 8 or len(digits) > 15:
		raise ValueError("Telefon numarası uluslararası formatta olmalı. Örn: +905551112233")
	return digits


def _normalize_lookup(text: str) -> str:
	text = (text or "").strip().casefold()
	text = unicodedata.normalize("NFKD", text)
	text = "".join(ch for ch in text if not unicodedata.combining(ch))
	text = text.replace("ı", "i")
	return re.sub(r"\s+", " ", text)


def _contact_key(name: str) -> str:
	return re.sub(r"[^a-z0-9]+", "_", _normalize_lookup(name)).strip("_") or "contact"


def _load_phone_book() -> dict:
	try:
		if PHONEBOOK_FILE.exists():
			payload = json.loads(PHONEBOOK_FILE.read_text(encoding="utf-8"))
			if isinstance(payload, dict):
				return payload
	except Exception:
		pass
	return {}


def _save_phone_book(phone_book: dict):
	PHONEBOOK_FILE.parent.mkdir(parents=True, exist_ok=True)
	PHONEBOOK_FILE.write_text(json.dumps(phone_book, indent=2, ensure_ascii=False), encoding="utf-8")


def _legacy_whatsapp_candidates() -> list[dict]:
	candidates = []
	memory = load_memory()
	contacts = memory.get("whatsapp_contacts", {})
	if isinstance(contacts, dict):
		for key, entry in contacts.items():
			if not isinstance(entry, dict):
				continue
			item = dict(entry)
			item.setdefault("display_name", key)
			item["source"] = "legacy_whatsapp"
			candidates.append(item)

	phone_book = _load_phone_book()
	for key, entry in phone_book.items():
		if not isinstance(entry, dict):
			continue
		item = dict(entry)
		item.setdefault("display_name", key)
		item["source"] = "phone_book"
		candidates.append(item)
	return candidates


def _resolve_contact(recipient_name: str) -> tuple[dict | None, str]:
	query = recipient_name.strip()
	if not query:
		return None, ""

	central = find_contacts("whatsapp", query)
	if len(central) > 1:
		return None, "ambiguous"
	if len(central) == 1:
		return central[0], "central"

	needle = _normalize_lookup(query)
	matches = []
	for item in _legacy_whatsapp_candidates():
		name = str(item.get("display_name", "") or "")
		aliases = item.get("aliases", [])
		names = [name]
		if isinstance(aliases, list):
			names.extend(str(a) for a in aliases)
		for n in names:
			norm = _normalize_lookup(n)
			if norm == needle or (needle and needle in norm):
				matches.append(item)
				break

	if len(matches) > 1:
		return None, "ambiguous"
	if len(matches) == 1:
		return matches[0], str(matches[0].get("source", "legacy"))
	return None, "not_found"


def _copy_to_clipboard(text: str) -> tuple[bool, str]:
	if HAS_PYPERCLIP:
		try:
			pyperclip.copy(text)
			return True, "pyperclip"
		except Exception as exc:
			return False, str(exc)
	safe = text.replace("'", "`'")
	try:
		subprocess.run(["powershell", "-Command", f"Set-Clipboard -Value '{safe}'"], check=True, timeout=5)
		return True, "powershell"
	except Exception as exc:
		return False, str(exc)


def _open_whatsapp_desktop(phone_number: str, message: str, include_text: bool) -> tuple[bool, str, str]:
	if include_text and message.strip():
		url = f"whatsapp://send?phone={phone_number}&text={urllib.parse.quote(message.strip())}"
	else:
		url = f"whatsapp://send?phone={phone_number}"
	try:
		os.startfile(url)  # type: ignore[attr-defined]
		return True, "startfile", url
	except Exception:
		try:
			subprocess.run(["cmd", "/c", "start", "", url], timeout=10)
			return True, "cmd_start", url
		except Exception as exc:
			return False, str(exc), url


def _open_whatsapp_web(phone_number: str, message: str, include_text: bool) -> tuple[bool, str, str]:
	if include_text and message.strip():
		url = f"https://web.whatsapp.com/send?phone={phone_number}&text={urllib.parse.quote(message.strip())}"
	else:
		url = f"https://web.whatsapp.com/send?phone={phone_number}"
	try:
		webbrowser.open(url)
		return True, "webbrowser", url
	except Exception as exc:
		return False, str(exc), url


def _find_window_with(title_part: str) -> tuple[bool, str]:
	if (title_part or "").strip().lower() == "whatsapp":
		wins = _whatsapp_desktop_windows()
		return (True, wins[0][1]) if wins else (False, "")
	try:
		import pygetwindow as gw
	except Exception:
		return False, "pygetwindow_missing"
	try:
		for win in gw.getAllWindows():
			title = (win.title or "").strip()
			if title and title_part.lower() in title.lower():
				return True, title
	except Exception as exc:
		return False, str(exc)
	return False, ""


def _whatsapp_desktop_windows() -> list:
	"""Real WhatsApp Desktop windows, matched by PROCESS, not by title.

	A title search for "whatsapp" also matches e.g. VS Code editing whatsapp.py;
	pasting a message + Enter there would be wrong.
	"""
	try:
		from actions.window_control import _enum_windows, _get_window_pid, _get_process_name, _proc_stem
	except Exception:
		return []
	out = []
	for hwnd, title in _enum_windows():
		proc = _proc_stem(_get_process_name(_get_window_pid(hwnd)))
		t = (title or "").strip().lower()
		if "whatsapp" in proc:
			out.append((hwnd, title))
		elif proc == "applicationframehost" and t.startswith("whatsapp"):
			# Store (UWP) version is hosted by ApplicationFrameHost
			out.append((hwnd, title))
	return out


def _foreground_is_whatsapp() -> bool:
	try:
		import ctypes
		fg = int(ctypes.windll.user32.GetForegroundWindow() or 0)
		return any(int(h) == fg for h, _t in _whatsapp_desktop_windows())
	except Exception:
		return False


def _focus_whatsapp_window() -> tuple[bool, str]:
	wins = _whatsapp_desktop_windows()
	if not wins:
		return False, "whatsapp_window_not_found"
	try:
		from actions.window_control import focus_window_verified
	except Exception as exc:
		return False, f"window_control_import_failed: {exc}"
	hwnd, title = wins[0]
	if focus_window_verified(hwnd):
		return True, title or ""
	return False, "focus_failed"


def _type_and_send(message: str, load_delay: float) -> tuple[bool, dict]:
	evidence = {"clipboard": "", "window_focus": "", "enter_pressed": False}
	if not HAS_PYAUTOGUI:
		return False, {**evidence, "error": "pyautogui_missing"}
	time.sleep(load_delay)
	ok_focus, focus_info = _focus_whatsapp_window()
	evidence["window_focus"] = focus_info
	if not ok_focus:
		return False, {**evidence, "error": "window_focus_failed"}
	ok_clip, clip_info = _copy_to_clipboard(message.strip())
	evidence["clipboard"] = clip_info
	if not ok_clip:
		return False, {**evidence, "error": "clipboard_failed"}
	try:
		time.sleep(0.3)
		pyautogui.hotkey("ctrl", "v")
		time.sleep(0.5)
		# Safety: only press Enter if WhatsApp is still the foreground window.
		if not _foreground_is_whatsapp():
			return False, {**evidence, "error": "focus_lost_before_enter"}
		pyautogui.press("enter")
		evidence["enter_pressed"] = True
		return True, evidence
	except Exception as exc:
		return False, {**evidence, "error": str(exc)}


def _wa_input_box_is_empty(message: str):
	"""After Enter: if the message box is empty, the message left it (= sent).

	Puts a marker in the clipboard, Ctrl+A / Ctrl+C in the focused box.
	True = empty (sent), False = text still there, None = cannot tell.
	"""
	if not HAS_PYAUTOGUI or not _foreground_is_whatsapp():
		return None
	try:
		import pyperclip
	except Exception:
		return None
	marker = f"__alex_check_{int(time.time() * 1000)}__"
	try:
		pyperclip.copy(marker)
		time.sleep(0.1)
		pyautogui.hotkey("ctrl", "a")
		time.sleep(0.05)
		pyautogui.hotkey("ctrl", "c")
		time.sleep(0.25)
		clip = pyperclip.paste() or ""
		pyautogui.press("end")
	except Exception:
		return None
	if clip == marker:
		return True
	if " ".join(clip.split()) == " ".join((message or "").split()):
		return False
	return None


def _capture_window_image_by_title(title_hint: str):
	"""Try to capture the window area for OCR using pygetwindow + pyautogui.
	Returns a PIL Image or None."""
	try:
		if not HAS_PYAUTOGUI:
			return None
		import pygetwindow as gw
		from PIL import Image
	except Exception:
		return None

	try:
		for win in gw.getAllWindows():
			title = (win.title or "").strip()
			if title and title_hint.lower() in title.lower():
				try:
					box = (win.left, win.top, win.width, win.height)
					img = pyautogui.screenshot(region=box)
					return img
				except Exception:
					# fallback to full screenshot
					return pyautogui.screenshot()
	except Exception:
		return None
	# if not found, return full screenshot as last resort
	try:
		return pyautogui.screenshot()
	except Exception:
		return None


def _verify_message_in_image(img, message: str) -> bool:
	if img is None or not HAS_PYTESSERACT:
		return False
	try:
		text = pytesseract.image_to_string(img)
		if not text:
			return False
		# exact message presence check (normalize simple whitespace)
		norm = " ".join(str(message or "").split())
		return norm in " ".join(text.split())
	except Exception:
		return False


def save_whatsapp_contact(display_name: str, phone_number: str, aliases: str = "") -> dict:
	evidence = {"platform": "whatsapp", "display_name": display_name, "phone_number": phone_number}
	if not display_name or not display_name.strip():
		return outcome_failure("Kişi adı boş olamaz.", evidence)

	try:
		normalized_phone = _normalize_phone(phone_number)
	except ValueError as exc:
		return outcome_failure(str(exc), evidence)

	alias_list = [part.strip() for part in (aliases or "").split(",") if part.strip()]
	contact_key = _contact_key(display_name)

	update_memory(
		{
			"whatsapp_contacts": {
				contact_key: {
					"value": f"+{normalized_phone}",
					"display_name": display_name.strip(),
					"aliases": alias_list,
				}
			}
		}
	)

	contact, created = upsert_contact(
		name=display_name.strip(),
		platform="whatsapp",
		aliases=alias_list,
		phone=f"+{normalized_phone}",
		verified_identity=True,
		metadata={"source": "save_whatsapp_contact"},
	)
	evidence["created"] = created
	evidence["contact"] = contact
	if created:
		return outcome_success(f"{display_name.strip()} WhatsApp kişilerine kaydedildi.", evidence, verified=True)
	return outcome_success(f"{display_name.strip()} zaten kayıtlıydı, bilgi güncellendi.", evidence, verified=True)


def find_whatsapp_contact(recipient_name: str = "", phone_number: str = "", app_target: str = "auto") -> dict:
	evidence = {
		"recipient_name": recipient_name,
		"phone_number": phone_number,
		"app_target": app_target,
		"contact_source": "",
		"window_verified": False,
		"window_title": "",
	}

	normalized_phone = ""
	if phone_number.strip():
		try:
			normalized_phone = _normalize_phone(phone_number)
		except ValueError as exc:
			return outcome_failure(str(exc), evidence)

	resolved_name = recipient_name.strip()
	if not normalized_phone and resolved_name:
		contact, source = _resolve_contact(resolved_name)
		evidence["contact_source"] = source
		if source == "ambiguous":
			return outcome_failure(
				"Aynı isimde birden fazla kişi bulundu. Lütfen daha net isim veya numara ver.",
				evidence,
				result="Kişi doğrulanamadı.",
				verified=True,
				confidence="HIGH",
			)
		if not contact:
			return outcome_failure(f"'{resolved_name}' için kayıtlı WhatsApp kişisi bulamadım.", evidence, result="Kişi bulunamadı.")

		stored_phone = str(contact.get("phone") or contact.get("value") or "").strip()
		try:
			normalized_phone = _normalize_phone(stored_phone)
		except ValueError:
			normalized_phone = ""
		resolved_name = str(contact.get("name") or contact.get("display_name") or resolved_name).strip()

	if not normalized_phone:
		return outcome_failure("WhatsApp kişisini bulmak için isim veya telefon gerekli.", evidence)

	target = (app_target or "auto").strip().lower()
	if target not in {"auto", "desktop", "web"}:
		target = "auto"

	desktop_first = target in {"auto", "desktop"}
	if desktop_first:
		ok, launch_info, url = _open_whatsapp_desktop(normalized_phone, "", include_text=False)
		evidence["launch_url"] = url
		evidence["launch_mode"] = "desktop"
		evidence["launch_info"] = launch_info
		if ok:
			time.sleep(2.0)
			win_ok, win_title = _find_window_with("whatsapp")
			evidence["window_verified"] = win_ok
			evidence["window_title"] = win_title
			if resolved_name:
				mark_contact_used("whatsapp", resolved_name, normalized_phone)
			if win_ok:
				return outcome_success(f"WhatsApp'ta {resolved_name or '+' + normalized_phone} sohbeti açıldı.", evidence, verified=True)
			return outcome_success(
				f"WhatsApp sohbet açma komutu çalıştı ancak pencere doğrulanamadı.",
				evidence,
				verified=False,
				confidence="MEDIUM",
			)
		if target == "desktop":
			return outcome_failure(f"WhatsApp Desktop açılamadı: {launch_info}", evidence, result="WhatsApp açılamadı.")

	ok_web, launch_info, url = _open_whatsapp_web(normalized_phone, "", include_text=False)
	evidence["launch_url"] = url
	evidence["launch_mode"] = "web"
	evidence["launch_info"] = launch_info
	if not ok_web:
		return outcome_failure(f"WhatsApp Web açılamadı: {launch_info}", evidence, result="WhatsApp açılamadı.")
	return outcome_success(
		f"WhatsApp Web'de {resolved_name or '+' + normalized_phone} için sohbet açma denemesi yapıldı.",
		evidence,
		verified=False,
		confidence="MEDIUM",
	)


def send_whatsapp_message(
	message: str,
	phone_number: str = "",
	recipient_name: str = "",
	send_now: bool = False,
	app_target: str = "auto",
) -> dict:
	evidence = {
		"platform": "whatsapp",
		"recipient_name": recipient_name,
		"phone_number": phone_number,
		"send_now": bool(send_now),
		"app_target": app_target,
		"operation_id": "",
		"duplicate_prevented": False,
		"contact_source": "",
		"window_verified": False,
	}
	clean_message = (message or "").strip()
	if not clean_message:
		return outcome_failure("Mesaj boş olamaz.", evidence)

	mode = "send" if send_now else "draft"
	operation_id, duplicate = begin_operation("whatsapp", recipient_name or phone_number, clean_message, mode)
	evidence["operation_id"] = operation_id
	if duplicate:
		evidence["duplicate_prevented"] = True
		return outcome_failure(
			"Aynı WhatsApp işlemi kısa süre içinde tekrarlandığı için duplicate gönderim engellendi.",
			evidence,
			result="Duplicate protection devrede: işlem tekrar çalıştırılmadı.",
			verified=True,
			confidence="HIGH",
		)

	normalized_phone = ""
	if phone_number and phone_number.strip():
		try:
			normalized_phone = _normalize_phone(phone_number)
		except ValueError as exc:
			finish_operation(operation_id, "failed", {"reason": str(exc)})
			return outcome_failure(str(exc), evidence)

	resolved_name = recipient_name.strip() if recipient_name else ""
	if not normalized_phone and resolved_name:
		contact, source = _resolve_contact(resolved_name)
		evidence["contact_source"] = source
		if source == "ambiguous":
			finish_operation(operation_id, "failed", {"reason": "ambiguous_contact"})
			return outcome_failure(
				"Aynı isimde birden fazla kişi bulundu. Lütfen numara veya daha net isim ver.",
				evidence,
				result="Kişi doğrulanamadı.",
				verified=True,
				confidence="HIGH",
			)
		if not contact:
			finish_operation(operation_id, "failed", {"reason": "contact_not_found"})
			return outcome_failure(
				f"'{resolved_name}' için kayıtlı telefon numarası bulamadım.",
				evidence,
				result="Mesaj gönderilemedi.",
			)
		stored_phone = str(contact.get("phone") or contact.get("value") or "").strip()
		try:
			normalized_phone = _normalize_phone(stored_phone)
		except ValueError:
			normalized_phone = ""
		resolved_name = str(contact.get("name") or contact.get("display_name") or resolved_name).strip()

	if not normalized_phone:
		finish_operation(operation_id, "failed", {"reason": "missing_phone"})
		return outcome_failure("WhatsApp mesajı için kişi adı veya telefon numarası gerekli.", evidence)

	target = (app_target or "auto").strip().lower()
	if target not in {"auto", "desktop", "web"}:
		target = "auto"

	label = resolved_name or f"+{normalized_phone}"
	desktop_first = target in {"auto", "desktop"}
	if desktop_first:
		include_text = not (send_now and HAS_PYAUTOGUI)
		ok, launch_info, url = _open_whatsapp_desktop(normalized_phone, clean_message, include_text=include_text)
		evidence["launch_url"] = url
		evidence["launch_mode"] = "desktop"
		evidence["launch_info"] = launch_info
		if ok:
			time.sleep(2.0)
			win_ok, win_title = _find_window_with("whatsapp")
			evidence["window_verified"] = win_ok
			evidence["window_title"] = win_title
			if not send_now:
				finish_operation(operation_id, "draft_prepared", evidence)
				if resolved_name:
					mark_contact_used("whatsapp", resolved_name, normalized_phone)
				if win_ok:
					return outcome_success(f"WhatsApp'ta {label} için taslak mesaj açıldı.", evidence, verified=True)
				return outcome_success(
					f"Taslak açma komutu çalıştı ancak WhatsApp penceresi doğrulanamadı.",
					evidence,
					verified=False,
					confidence="MEDIUM",
				)

			ok_send, send_evidence = _type_and_send(clean_message, DESKTOP_LOAD_DELAY)
			evidence["send_action"] = send_evidence
			if resolved_name:
				mark_contact_used("whatsapp", resolved_name, normalized_phone)
			if ok_send:
				time.sleep(0.6)
				box_empty = _wa_input_box_is_empty(clean_message)
				evidence["input_box_empty_after_enter"] = box_empty
				if box_empty is True:
					finish_operation(operation_id, "sent_verified", evidence)
					return outcome_success(f"{label} için WhatsApp mesajı gönderildi. Mesaj kutusu boşaldı.", evidence, verified=True, confidence="HIGH")
				if box_empty is False:
					finish_operation(operation_id, "failed", evidence)
					return outcome_failure("Mesaj yazıldı ama hâlâ mesaj kutusunda duruyor; gönderilmedi.", evidence, result="Mesaj gönderilmedi.", verified=True, confidence="HIGH")
				# Attempt lightweight OCR-based verification of the sent message
				img = _capture_window_image_by_title(win_title or "whatsapp")
				verified = False
				if img is not None and HAS_PYTESSERACT:
					try:
						verified = _verify_message_in_image(img, clean_message)
					except Exception:
						verified = False
				if verified:
					finish_operation(operation_id, "sent_verified", evidence)
					return outcome_success(
						f"{label} için mesaj gönderildi ve doğrulandı.",
						evidence,
						verified=True,
						confidence="HIGH",
					)
				# not verified
				finish_operation(operation_id, "sent_unverified", evidence)
				return outcome_success(
					f"{label} için gönderim işlemi tetiklendi ancak gönderildiği doğrulanamadı.",
					evidence,
					verified=False,
					confidence="LOW",
				)

			finish_operation(operation_id, "failed", evidence)
			return outcome_failure(
				"WhatsApp sohbeti açıldı ancak otomatik gönderim tamamlanamadı.",
				evidence,
				result="Mesaj gönderimi doğrulanamadı.",
				verified=False,
				confidence="LOW",
			)
		if target == "desktop":
			finish_operation(operation_id, "failed", evidence)
			return outcome_failure(f"WhatsApp Desktop açılamadı: {launch_info}", evidence, result="Mesaj gönderilemedi.")

	ok, launch_info, url = _open_whatsapp_web(normalized_phone, clean_message, include_text=True)
	evidence["launch_url"] = url
	evidence["launch_mode"] = "web"
	evidence["launch_info"] = launch_info
	if not ok:
		finish_operation(operation_id, "failed", evidence)
		return outcome_failure(f"WhatsApp Web açılamadı: {launch_info}", evidence, result="Mesaj gönderilemedi.")

	if not send_now:
		finish_operation(operation_id, "draft_prepared", evidence)
		return outcome_success(
			f"WhatsApp Web'de {label} için taslak mesaj açıldı.",
			evidence,
			verified=False,
			confidence="MEDIUM",
		)

	if not HAS_PYAUTOGUI:
		finish_operation(operation_id, "sent_unverified", evidence)
		return outcome_success(
			f"WhatsApp Web açıldı; {label} için mesaj hazırlandı ancak otomatik gönderim doğrulanamadı.",
			evidence,
			verified=False,
			confidence="LOW",
		)

	try:
		time.sleep(WEB_LOAD_DELAY)
		pyautogui.press("enter")
		evidence["send_action"] = {"enter_pressed": True}
		# Try verification via screenshot+OCR
		img = _capture_window_image_by_title("whatsapp")
		verified = False
		if img is not None and HAS_PYTESSERACT:
			try:
				verified = _verify_message_in_image(img, clean_message)
			except Exception:
				verified = False
		if verified:
			finish_operation(operation_id, "sent_verified", evidence)
			return outcome_success(
				f"{label} için web gönderimi yapıldı ve doğrulandı.",
				evidence,
				verified=True,
				confidence="HIGH",
			)
		finish_operation(operation_id, "sent_unverified", evidence)
		return outcome_success(
			f"{label} için web gönderimi tetiklendi ancak gönderildiği doğrulanamadı.",
			evidence,
			verified=False,
			confidence="LOW",
		)
	except Exception as exc:
		evidence["send_error"] = str(exc)
		finish_operation(operation_id, "failed", evidence)
		return outcome_failure(
			f"WhatsApp Web açıldı ama otomatik gönderim yapılamadı: {exc}",
			evidence,
			result="Mesaj gönderimi doğrulanamadı.",
			verified=False,
			confidence="LOW",
		)


def _unfold_vcf_lines(text: str) -> list[str]:
	unfolded = []
	for raw_line in text.splitlines():
		line = raw_line.rstrip("\r\n")
		if line.startswith((" ", "\t")) and unfolded:
			unfolded[-1] += line[1:]
		else:
			unfolded.append(line)
	return unfolded


def import_phone_book_from_vcf(vcf_path: str) -> dict:
	source = Path(vcf_path).expanduser()
	evidence = {"source": str(source), "imported": 0, "skipped": 0}
	if not source.exists():
		return outcome_failure(f"Rehber dosyası bulunamadı: {source}", evidence)

	try:
		text = source.read_text(encoding="utf-8", errors="ignore")
	except Exception as exc:
		return outcome_failure(f"Rehber dosyası okunamadı: {exc}", evidence)

	entries = {}
	current_lines = []
	imported = 0
	skipped = 0

	def _flush_card(lines: list[str]):
		nonlocal imported, skipped
		if not lines:
			return
		display_name = ""
		aliases = []
		numbers = []
		for line in lines:
			upper = line.upper()
			if upper.startswith("FN:"):
				display_name = line.split(":", 1)[1].strip()
			elif upper.startswith("N:") and not display_name:
				parts = [part.strip() for part in line.split(":", 1)[1].split(";") if part.strip()]
				if parts:
					display_name = " ".join(reversed(parts[:2])).strip()
			elif "TEL" in upper and ":" in line:
				number = line.split(":", 1)[1].strip()
				if number:
					numbers.append(number)

		if not display_name or not numbers:
			skipped += 1
			return

		normalized_numbers = []
		for raw_number in numbers:
			try:
				normalized_numbers.append("+" + _normalize_phone(raw_number))
			except ValueError:
				continue
		if not normalized_numbers:
			skipped += 1
			return

		if " " in display_name:
			aliases.extend(part for part in display_name.split() if len(part) > 1)
		key = _contact_key(display_name)
		entries[key] = {
			"display_name": display_name,
			"value": normalized_numbers[0],
			"numbers": normalized_numbers,
			"aliases": sorted({alias for alias in aliases if _normalize_lookup(alias) != _normalize_lookup(display_name)}),
			"source": "vcf_import",
		}
		imported += 1

	for line in _unfold_vcf_lines(text):
		if line.upper() == "BEGIN:VCARD":
			current_lines = []
		elif line.upper() == "END:VCARD":
			_flush_card(current_lines)
			current_lines = []
		else:
			current_lines.append(line)

	phone_book = _load_phone_book()
	phone_book.update(entries)
	_save_phone_book(phone_book)

	evidence["imported"] = imported
	evidence["skipped"] = skipped
	return outcome_success(f"{imported} rehber kişisi içe aktarıldı, {skipped} kayıt atlandı.", evidence, verified=True)
