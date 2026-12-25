"""Publish approved posts whose time has come.
Auth: tokens are injected by the environment's network secrets as 'Authorization: Bearer ...'
     for graph.instagram.com, graph.threads.net and graph.facebook.com (no tokens in code or env).
Env: MEDIA_BASE (public base URL of the images, e.g. raw GitHub URL).
     ONLY  optional comma list of platforms to handle in this run (instagram,threads,facebook).
     SLUGS optional comma list of post slugs to handle in this run.
queue.json: list of posts with fields slug, image (file name) or images (list of file names = carousel/gallery, 2-10) or video (.mp4 = reel: IG REELS, Threads VIDEO, FB Page video), caption, threads_text, optional threads_reply
            (text posted as a reply under the Threads post, e.g. a quiz answer; id in ids.threads_reply), publish_at (ISO UTC),
            approved (bool, set only after Elena's OK), status, ids.
Each platform is handled on its own:
  status_instagram / status_threads / status_facebook  ('published' | 'failed')
  error_instagram  / error_threads  / error_facebook   (last error, removed after success)
  ids.instagram, ids.threads, facebook_post_id         (post ids)
A failure on one platform is recorded and does not stop the others or the script.
A platform that already has an id is never posted again.
status (overall): 'published' when all platforms have an id, 'partial' when some do, 'failed' when none.
Usage: python3 publish.py queue.json [--dry]
Only posts with approved==true and publish_at <= now are published. Nothing else is touched.
"""
import json, os, sys, time, urllib.request, urllib.parse, urllib.error, datetime
# Instagram goes through the Facebook Graph API: the IG Business account is linked to the Facebook Page,
# and the graph.facebook.com network secret (page token) already works for the Page posts.
IG_USER_ID = '17841412983905507'  # @kumi.english.app
IG = 'https://graph.facebook.com/v27.0'
TH = 'https://graph.threads.net/v1.0'
FB_PAGE_ID = '1471238842734444'  # Facebook Page "Kumi English App"
FB_PHOTOS = f'https://graph.facebook.com/v27.0/{FB_PAGE_ID}/photos'
PLATFORMS = ('instagram', 'threads', 'facebook')
THREADS_MAX = 500  # Threads API rejects longer text (code 100)

def call(url, params, method='POST'):
    params = {k: v for k, v in params.items() if not (k == 'access_token' and not v)}
    data = urllib.parse.urlencode(params).encode()
    req = urllib.request.Request(url if method == 'POST' else url + '?' + data.decode(), data=data if method == 'POST' else None, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        body = e.read().decode('utf-8', 'replace')[:400]
        raise RuntimeError(f'HTTP {e.code}: {body}') from None

def wait_ready(base, cid, token, field='status_code', tries=30):
    for _ in range(tries):
        s = call(f'{base}/{cid}', {'fields': field, 'access_token': token} if token else {'fields': field}, 'GET')
        if s.get(field) in ('FINISHED', None): return
        if s.get(field) == 'ERROR': raise RuntimeError(f'container {cid} error')
        time.sleep(5)

_PAGE_TOKEN = None
def page_token():
    """Page access token for the Kumi page, fetched at runtime with the graph.facebook.com secret.
    Works with a system-user token (or a page token that can read its own access_token).
    Returns None if it cannot be fetched; callers then rely on the Authorization header alone
    (the behaviour that already works today), so nothing breaks."""
    global _PAGE_TOKEN
    if _PAGE_TOKEN is None:
        try:
            r = call(f'https://graph.facebook.com/v27.0/{FB_PAGE_ID}', {'fields': 'access_token'}, 'GET')
            t = r.get('access_token') or ''
            # Check the token before using it: an explicit access_token overrides the header, so a bad one would break every call.
            if t:
                call(f'https://graph.facebook.com/v27.0/{FB_PAGE_ID}', {'fields': 'id', 'access_token': t}, 'GET')
            _PAGE_TOKEN = t
        except Exception as e:
            print(f'  page token not fetched, using header auth only: {str(e)[:120]}')
            _PAGE_TOKEN = ''
    return _PAGE_TOKEN or None

def with_token(params):
    t = page_token()
    if t: params = dict(params, access_token=t)
    return params

def post_instagram(img_url, caption):
    # Instagram Business account linked to the Page; graph.facebook.com with the page token.
    c = call(f'{IG}/{IG_USER_ID}/media', with_token({'image_url': img_url, 'caption': caption}))
    wait_ready(IG, c['id'], page_token())
    return call(f'{IG}/{IG_USER_ID}/media_publish', with_token({'creation_id': c['id']}))['id']

def post_threads(img_url, text):
    t = os.environ.get('THREADS_TOKEN', '')
    c = call(f'{TH}/me/threads', {'media_type': 'IMAGE', 'image_url': img_url, 'text': text, 'access_token': t})
    wait_ready(TH, c['id'], t, 'status')
    return call(f'{TH}/me/threads_publish', {'creation_id': c['id'], 'access_token': t})['id']

def post_threads_reply(parent_id, text):
    # Text-only reply under our own Threads post (used e.g. for a quiz answer).
    t = os.environ.get('THREADS_TOKEN', '')
    c = call(f'{TH}/me/threads', {'media_type': 'TEXT', 'text': text, 'reply_to_id': parent_id, 'access_token': t})
    wait_ready(TH, c['id'], t, 'status')
    return call(f'{TH}/me/threads_publish', {'creation_id': c['id'], 'access_token': t})['id']

# ---- carousels (gallery posts): queue entry has "images": [..] instead of "image" ----
def post_instagram_carousel(urls, caption):
    kids = []
    for u in urls:
        c = call(f'{IG}/{IG_USER_ID}/media', with_token({'image_url': u, 'is_carousel_item': 'true'}))
        kids.append(c['id'])
    for k in kids: wait_ready(IG, k, page_token())
    c = call(f'{IG}/{IG_USER_ID}/media', with_token({'media_type': 'CAROUSEL', 'children': ','.join(kids), 'caption': caption}))
    wait_ready(IG, c['id'], page_token())
    return call(f'{IG}/{IG_USER_ID}/media_publish', with_token({'creation_id': c['id']}))['id']

def post_threads_carousel(urls, text):
    t = os.environ.get('THREADS_TOKEN', '')
    kids = [call(f'{TH}/me/threads', {'media_type': 'IMAGE', 'image_url': u, 'is_carousel_item': 'true', 'access_token': t})['id'] for u in urls]
    for k in kids: wait_ready(TH, k, t, 'status')
    c = call(f'{TH}/me/threads', {'media_type': 'CAROUSEL', 'children': ','.join(kids), 'text': text, 'access_token': t})
    wait_ready(TH, c['id'], t, 'status')
    return call(f'{TH}/me/threads_publish', {'creation_id': c['id'], 'access_token': t})['id']

def post_facebook_carousel(urls, caption):
    # Multi-photo Page post: upload photos unpublished, then one feed post that attaches them.
    ids = [call(FB_PHOTOS, with_token({'url': u, 'published': 'false'}))['id'] for u in urls]
    params = {'message': caption}
    for i, fid in enumerate(ids): params[f'attached_media[{i}]'] = json.dumps({'media_fbid': fid})
    return call(f'https://graph.facebook.com/v27.0/{FB_PAGE_ID}/feed', with_token(params))['id']

# ---- video (reels): queue entry has "video": "<file>.mp4" instead of "image" ----
def post_instagram_reel(video_url, caption):
    c = call(f'{IG}/{IG_USER_ID}/media', with_token({'media_type': 'REELS', 'video_url': video_url, 'caption': caption, 'share_to_feed': 'true'}))
    wait_ready(IG, c['id'], page_token(), tries=120)  # video processing can take minutes
    return call(f'{IG}/{IG_USER_ID}/media_publish', with_token({'creation_id': c['id']}))['id']

def post_threads_video(video_url, text):
    t = os.environ.get('THREADS_TOKEN', '')
    c = call(f'{TH}/me/threads', {'media_type': 'VIDEO', 'video_url': video_url, 'text': text, 'access_token': t})
    wait_ready(TH, c['id'], t, 'status', tries=120)
    return call(f'{TH}/me/threads_publish', {'creation_id': c['id'], 'access_token': t})['id']

def post_facebook_video(video_url, caption):
    # Page video post from a public URL (Facebook downloads it).
    r = call(f'https://graph.facebook.com/v27.0/{FB_PAGE_ID}/videos', with_token({'file_url': video_url, 'description': caption}))
    return r.get('post_id') or r['id']

def need_reply(p):
    return bool(p.get('threads_reply')) and not p.get('ids', {}).get('threads_reply')

def post_facebook(img_url, caption):
    r = call(FB_PHOTOS, with_token({'url': img_url, 'message': caption}))
    return r.get('post_id') or r['id']

def get_id(p, plat):
    if plat == 'facebook': return p.get('facebook_post_id')
    return p.get('ids', {}).get(plat)

def set_id(p, plat, pid):
    if plat == 'facebook': p['facebook_post_id'] = pid
    else: p.setdefault('ids', {})[plat] = pid

def migrate(p):
    # Older entries kept Facebook as facebook_status/facebook_error.
    if 'facebook_status' in p: p.setdefault('status_facebook', p.pop('facebook_status'))
    if 'facebook_error' in p: p.setdefault('error_facebook', p.pop('facebook_error'))

def overall(p):
    done = sum(1 for x in PLATFORMS if get_id(p, x))
    return 'published' if done == len(PLATFORMS) else ('partial' if done else 'failed')

def send(plat, p, url):
    if p.get('video'):
        if plat == 'instagram': return post_instagram_reel(url, p['caption'])
        if plat == 'threads':
            if len(p['threads_text']) > THREADS_MAX:
                raise RuntimeError(f"threads_text is {len(p['threads_text'])} characters, Threads allows {THREADS_MAX}; not sent")
            return post_threads_video(url, p['threads_text'])
        return post_facebook_video(url, p['caption'])
    if isinstance(url, list):
        if plat == 'instagram': return post_instagram_carousel(url, p['caption'])
        if plat == 'threads':
            if len(p['threads_text']) > THREADS_MAX:
                raise RuntimeError(f"threads_text is {len(p['threads_text'])} characters, Threads allows {THREADS_MAX}; not sent")
            return post_threads_carousel(url, p['threads_text'])
        return post_facebook_carousel(url, p['caption'])
    if plat == 'instagram': return post_instagram(url, p['caption'])
    if plat == 'threads':
        if len(p['threads_text']) > THREADS_MAX:
            raise RuntimeError(f"threads_text is {len(p['threads_text'])} characters, Threads allows {THREADS_MAX}; not sent")
        return post_threads(url, p['threads_text'])
    return post_facebook(url, p['caption'])

def describe(plat, url):
    if isinstance(url, list): return f'carousel of {len(url)} images: ' + ', '.join(url)
    if plat == 'instagram': return f'POST {IG}/{IG_USER_ID}/media fields=image_url,caption image_url={url} -> POST {IG}/{IG_USER_ID}/media_publish'
    if plat == 'threads': return f'POST {TH}/me/threads fields=media_type,image_url,text image_url={url} -> POST {TH}/me/threads_publish'
    return f'POST {FB_PHOTOS} fields=url,message url={url}'

def main(qpath, dry=False):
    q = json.load(open(qpath)); now = datetime.datetime.now(datetime.timezone.utc)
    base = os.environ.get('MEDIA_BASE', '').rstrip('/')
    only = [x.strip() for x in os.environ.get('ONLY', '').split(',') if x.strip()] or list(PLATFORMS)
    slugs = {x.strip() for x in os.environ.get('SLUGS', '').split(',') if x.strip()}
    for x in only:
        if x not in PLATFORMS: sys.exit(f'unknown platform in ONLY: {x}')
    for p in q:
        if slugs and p['slug'] not in slugs: continue
        if not p.get('approved'):
            if dry: print('skip (not approved)', p['slug'])
            continue
        if datetime.datetime.fromisoformat(p['publish_at']) > now:
            if dry: print('skip (not due yet)', p['slug'], p['publish_at'])
            continue
        todo = [x for x in only if not get_id(p, x)]
        reply_due = 'threads' in only and need_reply(p)
        if not todo and not reply_due: continue
        url = [f"{base}/{x}" for x in p['images']] if p.get('images') else f"{base}/{p.get('video') or p['image']}"
        if dry:
            print('would publish', p['slug'], url)
            for x in todo: print(f'  {x}: {describe(x, url)}')
            if 'threads' in todo and len(p['threads_text']) > THREADS_MAX:
                print(f"  WARNING threads_text is {len(p['threads_text'])} characters (max {THREADS_MAX}), Threads will be skipped as failed")
            if reply_due:
                print(f"  threads reply ({len(p['threads_reply'])} chars): POST {TH}/me/threads media_type=TEXT reply_to_id=<threads post id> -> threads_publish")
            continue
        migrate(p)
        for x in todo:
            try:
                set_id(p, x, send(x, p, url))
                p[f'status_{x}'] = 'published'; p.pop(f'error_{x}', None)
            except Exception as e:
                p[f'status_{x}'] = 'failed'; p[f'error_{x}'] = str(e)[:500]
            p['status'] = overall(p)
            if p['status'] == 'published': p.setdefault('published_at', now.isoformat())
            json.dump(q, open(qpath, 'w'), ensure_ascii=False, indent=1)
            print(p['slug'], x, p[f'status_{x}'], get_id(p, x) or p.get(f'error_{x}', ''))
        # Threads reply (threads_reply): sent once the main Threads post exists; a failure is retried on the next run.
        if 'threads' in only and need_reply(p) and get_id(p, 'threads'):
            try:
                if len(p['threads_reply']) > THREADS_MAX: raise RuntimeError(f"threads_reply is {len(p['threads_reply'])} characters; not sent")
                p.setdefault('ids', {})['threads_reply'] = post_threads_reply(get_id(p, 'threads'), p['threads_reply'])
                p.pop('error_threads_reply', None)
            except Exception as e:
                p['error_threads_reply'] = str(e)[:500]
            json.dump(q, open(qpath, 'w'), ensure_ascii=False, indent=1)
            print(p['slug'], 'threads_reply', p['ids'].get('threads_reply') or p.get('error_threads_reply', ''))

if __name__ == '__main__':
    main(sys.argv[1], '--dry' in sys.argv)
