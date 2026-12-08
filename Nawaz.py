import time
import threading
import requests

TOKEN = '9264793143:AAGfLuxKxFvHjoC9R9HzsnA1BQ63YLC1n-4'
BASE = f'https://api.telegram.org/bot{TOKEN}/'
EMOJIS = ['😁', '🤢', '😃', '🤣', '😎', '🔥', '😜', '🤡', '👀', '💀', '🕷️', '😂', '🥳', '😈', '🤩']
state_by_chat = {}
lock = threading.Lock()

class TelegramError(Exception):
    def __init__(self, description, retry_after=0):
        super().__init__(description)
        self.retry_after = retry_after

def api(method, **params):
    response = requests.post(BASE + method, json=params, timeout=35)
    try:
        result = response.json()
    except ValueError:
        raise TelegramError('Telegram returned an invalid response')
    if not result.get('ok'):
        raise TelegramError(result.get('description', 'Telegram error'), result.get('parameters', {}).get('retry_after', 0))
    return result.get('result')

def send(chat, text, **extra):
    return api('sendMessage', chat_id=chat, text=text, **extra)

def default_state():
    return {'name': '', 'name_active': False, 'name_index': 0, 'name_due': 0, 'reply': '', 'reply_target': None, 'reply_active': False, 'reaction': '🤣', 'react_target': None, 'react_active': False}

def is_admin(chat, user):
    try:
        return api('getChatMember', chat_id=chat, user_id=user)['status'] in ('administrator', 'creator')
    except Exception:
        return False

def rotate():
    while True:
        time.sleep(0.05)
        with lock:
            due = [(chat, s['name'], s['name_index']) for chat, s in state_by_chat.items() if s['name_active'] and time.monotonic() >= s['name_due']]
            for chat, _, _ in due:
                state_by_chat[chat]['name_due'] = float('inf')
        for chat, name, index in due:
            try:
                api('setChatTitle', chat_id=chat, title=name + ' ' + EMOJIS[index % len(EMOJIS)])
                delay = 0.1
                advance = True
            except TelegramError as e:
                delay = max(e.retry_after, 5)
                advance = False
                print(f'Name change failed: {e}. Retrying in {delay}s.', flush=True)
            except Exception:
                delay = 5
                advance = False
                print('Name change failed. Retrying in 5s.', flush=True)
            with lock:
                s = state_by_chat.get(chat)
                if s and s['name_active'] and s['name'] == name and s['name_index'] == index:
                    if advance: s['name_index'] += 1
                    s['name_due'] = time.monotonic() + delay

MENU = '''NAWAZ KINNAR BOT🕷️

/setnames Group name — cycle emojis after this name
/stopnames — stop name changes
/reply @username Your message — reply only to that user
/setreply Your message — reply to everyone
/stop — stop replies
/resume — resume replies
/react 🤣 — react to everyone with this emoji
/react @username — react only to that user, using the current emoji
/react @username 🤣 — choose both user and emoji
/stopreact — stop reactions
/status — show settings
/start — show this menu'''

def handle(message):
    chat = message.get('chat', {})
    if chat.get('type') not in ('group', 'supergroup'): return
    chat_id = chat['id']
    sender = message.get('from') or {}
    if not sender or sender.get('is_bot'): return
    text = message.get('text', '')
    if text.startswith('/'):
        cmd, _, value = text.partition(' ')
        cmd, value = cmd.split('@')[0].lower(), value.strip()
        if cmd == '/start':
            send(chat_id, MENU)
            return
        if cmd not in ('/setnames', '/stopnames', '/reply', '/setreply', '/stop', '/resume', '/react', '/stopreact', '/status'): return
        if not is_admin(chat_id, sender['id']):
            send(chat_id, 'Only group administrators can change settings.')
            return
        with lock:
            s = state_by_chat.setdefault(chat_id, default_state())
            if cmd == '/setnames':
                if not value or len(value) > 120:
                    answer = 'Use /setnames followed by a name (up to 120 characters).'
                else:
                    s.update(name=value, name_active=True, name_index=0, name_due=0)
                    answer = 'Name rotation started. Use /stopnames to stop.'
            elif cmd == '/stopnames':
                s['name_active'] = False
                answer = 'Name rotation stopped.'
            elif cmd == '/reply':
                target, sep, reply = value.partition(' ')
                if not sep or not target.startswith('@') or len(target) < 2 or not reply.strip():
                    answer = 'Use: /reply @username Your message'
                else:
                    s.update(reply_target=target[1:].lower(), reply=reply.strip(), reply_active=True)
                    answer = 'Targeted replies started. Use /stop to stop.'
            elif cmd == '/setreply':
                if not value: answer = 'Use: /setreply Your message'
                else:
                    s.update(reply_target=None, reply=value, reply_active=True)
                    answer = 'Replies to everyone started. Use /stop to stop.'
            elif cmd == '/stop':
                s['reply_active'] = False
                answer = 'Replies stopped.'
            elif cmd == '/resume':
                if not s['reply']: answer = 'Set a reply first with /reply or /setreply.'
                else:
                    s['reply_active'] = True
                    answer = 'Replies resumed.'
            elif cmd == '/react':
                parts = value.split()
                if not parts or len(parts) > 2 or (len(parts) == 2 and not parts[0].startswith('@')) or (parts[0].startswith('@') and len(parts[0]) < 2):
                    answer = 'Use /react 🤣, /react @username, or /react @username 🤣'
                else:
                    if parts[0].startswith('@'):
                        s['react_target'] = parts[0][1:].lower()
                        if len(parts) == 2: s['reaction'] = parts[1]
                    else:
                        s['react_target'] = None
                        s['reaction'] = parts[0]
                    s['react_active'] = True
                    answer = f"Reactions on: {s['reaction']} for " + ('@' + s['react_target'] if s['react_target'] else 'everyone') + '. Use /stopreact to stop.'
            elif cmd == '/stopreact':
                s['react_active'] = False
                answer = 'Reactions stopped.'
            else:
                answer = ('Name rotation: ' + ('on' if s['name_active'] else 'off') + '\nReplies: ' + ('on' if s['reply_active'] else 'off') + '\nReactions: ' + ('on' if s['react_active'] else 'off'))
        send(chat_id, answer)
        return
    with lock:
        s = state_by_chat.get(chat_id, default_state()).copy()
    username = (sender.get('username') or '').lower()
    if s['reply_active'] and (s['reply_target'] is None or username == s['reply_target']):
        try:
            send(chat_id, s['reply'], reply_parameters={'message_id': message['message_id'], 'allow_sending_without_reply': True})
        except TelegramError as e: print(f'Reply failed: {e}', flush=True)
        except Exception: print('Reply failed due to a connection error.', flush=True)
    if s['react_active'] and (s['react_target'] is None or username == s['react_target']):
        try:
            api('setMessageReaction', chat_id=chat_id, message_id=message['message_id'], reaction=[{'type': 'emoji', 'emoji': s['reaction']}])
        except TelegramError as e: print(f'Reaction failed: {e}', flush=True)
        except Exception: print('Reaction failed due to a connection error.', flush=True)
Consultation
def main():
    if TOKEN == 'YOUR_BOT_TOKEN':
        print('Add your token on the TOKEN line first.')
        return
    threading.Thread(target=rotate, daemon=True).start()
    offset = None
    print('Bot is running.', flush=True)
    while True:
        try:
            updates = api('getUpdates', offset=offset, timeout=30, allowed_updates=['message'])
            for update in updates:
                offset = update['update_id'] + 1
                try: handle(update.get('message', {}))
                except TelegramError as e: print(f'Command failed: {e}', flush=True)
                except Exception: print('Message handling failed. Check connection and permissions.', flush=True)
        except TelegramError as e:
            delay = max(e.retry_after, 5)
            print(f'Telegram error: {e}. Retrying in {delay}s.', flush=True)
            time.sleep(delay)
        except Exception:
            print('Connection error. Retrying in 5s.', flush=True)
            time.sleep(5)

if __name__ == '__main__': main()
