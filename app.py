import base64
import io
import json
import os
import random
import re
import urllib.parse

from PIL import Image
import requests
import streamlit as st

# ページの設定
st.set_page_config(
    page_title="Ｔroom - LINE風チャット", page_icon="💬", layout="centered"
)

# スタイリング（LINE風チャット＆丸型アイコン・画像デザイン用）
st.markdown(
    """
<style>
.chat-row {
    display: flex;
    align-items: flex-start;
    margin-bottom: 15px;
    width: 100%;
}
.chat-row.user {
    flex-direction: row-reverse;
}
.avatar {
    width: 42px;
    height: 42px;
    border-radius: 50%;
    object-fit: cover;
    background-color: #f0f2f5;
    margin: 0 10px;
    box-shadow: 0 2px 4px rgba(0,0,0,0.15);
    flex-shrink: 0;
}
.avatar-circle-preview {
    width: 96px;
    height: 96px;
    border-radius: 50%;
    object-fit: cover;
    border: 2px solid #84eb63;
    box-shadow: 0 2px 6px rgba(0,0,0,0.18);
    display: block;
    margin: 6px auto 10px auto;
}
.bubble-container {
    max-width: 75%;
}
.sender-name {
    font-size: 12px;
    color: #666;
    margin-bottom: 3px;
}
.chat-row.user .sender-name {
    text-align: right;
}
.bubble {
    padding: 10px 14px;
    border-radius: 15px;
    font-size: 15px;
    line-height: 1.5;
    word-break: break-all;
    position: relative;
}
.chat-row.ai .bubble {
    background-color: #ffffff;
    color: #333;
    border-top-left-radius: 2px;
    box-shadow: 0 1px 2px rgba(0,0,0,0.1);
}
.chat-row.user .bubble {
    background-color: #84eb63;
    color: #000;
    border-top-right-radius: 2px;
    box-shadow: 0 1px 2px rgba(0,0,0,0.1);
}
.chat-img-container {
    position: relative;
    width: 100%;
    margin-top: 8px;
    margin-bottom: 8px;
}
.chat-img {
    width: 100%;
    max-height: 280px;
    object-fit: cover;
    border-radius: 10px;
    box-shadow: 0 1px 3px rgba(0,0,0,0.1);
}
</style>
""",
    unsafe_allow_html=True,
)


def get_secret_or_env(key_name: str, default: str = "") -> str:
  try:
    if key_name in st.secrets and st.secrets[key_name]:
      return str(st.secrets[key_name])
  except Exception:
    pass
  return os.environ.get(key_name, default)


# サイドバー：設定メニュー
st.sidebar.markdown("## ⚙️ 設定メニュー")
default_dify_key = get_secret_or_env(
    "DIFY_API_KEY", "app-pAwP6UDpxXlomy9C7nqG5t8Q"
)
default_dify_base = get_secret_or_env(
    "DIFY_API_BASE_URL", "https://api.dify.ai/v1"
)
default_fal_key = get_secret_or_env("FAL_KEY", "")
default_fal_endpoint = get_secret_or_env(
    "FAL_EDIT_ENDPOINT", "https://fal.run/fal-ai/flux-pro/kontext"
)

api_key = st.sidebar.text_input(
    "Dify APIキー", type="password", value=default_dify_key
)
api_base_url = st.sidebar.text_input("API Base URL", value=default_dify_base)

st.sidebar.markdown("---")
st.sidebar.markdown("### ✨ fal.ai 着せ替え・編集API設定")
fal_api_key = st.sidebar.text_input(
    "fal.ai APIキー",
    type="password",
    value=default_fal_key,
    help="ベース画像を参照して着せ替え・シーン生成を行うときに使用します。",
)
fal_endpoint = st.sidebar.text_input(
    "fal.ai エンドポイントURL",
    value=default_fal_endpoint,
    help="例: https://fal.run/fal-ai/flux-pro/kontext",
)

st.sidebar.markdown("---")
st.sidebar.markdown("### 🖼️ キャラクターアイコン設定")
default_ai_icon = "https://api.iconify.design/noto:girl.svg"
user_default_icon = "https://api.iconify.design/noto:boy.svg"

# アイコン用セッションステートの初期化（永続保持）
if "yuuka_avatar" not in st.session_state:
  st.session_state.yuuka_avatar = default_ai_icon
if "aoi_avatar" not in st.session_state:
  st.session_state.aoi_avatar = default_ai_icon
if "noa_avatar" not in st.session_state:
  st.session_state.noa_avatar = default_ai_icon
if "user_avatar" not in st.session_state:
  st.session_state.user_avatar = user_default_icon

# ベース画像（着せ替え・シーン生成用の元絵：トリミングなし）のセッション保持
if "yuuka_base_image" not in st.session_state:
  st.session_state.yuuka_base_image = None
if "aoi_base_image" not in st.session_state:
  st.session_state.aoi_base_image = None
if "noa_base_image" not in st.session_state:
  st.session_state.noa_base_image = None


def image_to_data_url(pil_image, img_format="JPEG", quality=90):
  buffered = io.BytesIO()
  save_fmt = "PNG" if img_format.upper() == "PNG" else "JPEG"
  if save_fmt == "JPEG":
    pil_image.convert("RGB").save(buffered, format="JPEG", quality=quality)
    mime = "image/jpeg"
  else:
    pil_image.save(buffered, format="PNG")
    mime = "image/png"
  encoded = base64.b64encode(buffered.getvalue()).decode("utf-8")
  return f"data:{mime};base64,{encoded}"


def process_avatar_easy(uploaded_file, default_url, key_prefix):
  """丸枠プレビュー付きでズーム・上下左右位置を直感的に調整して正方形化する関数"""
  if uploaded_file is not None:
    try:
      image = Image.open(uploaded_file).convert("RGB")
      width, height = image.size
      st.sidebar.markdown(f"**{uploaded_file.name} の○枠調整**")
      zoom = st.sidebar.slider(
          "ズーム（拡大・縮小）",
          0.7,
          3.0,
          1.0,
          0.05,
          key=f"{key_prefix}_zoom",
      )
      pos_x_pct = st.sidebar.slider(
          "左右の位置（%）",
          0,
          100,
          50,
          1,
          key=f"{key_prefix}_pos_x",
      )
      pos_y_pct = st.sidebar.slider(
          "上下の位置（%）",
          0,
          100,
          50,
          1,
          key=f"{key_prefix}_pos_y",
      )
      min_side = min(width, height)
      crop_size = max(16, int(min_side / zoom))
      if crop_size <= width:
        max_x = width - crop_size
        left = int(max_x * (pos_x_pct / 100.0))
        cropped = image.crop((left, 0, left + crop_size, min(height, crop_size)))
        if cropped.height < crop_size:
          canvas = Image.new("RGB", (crop_size, crop_size), (255, 255, 255))
          top_pad = int((crop_size - cropped.height) * (pos_y_pct / 100.0))
          canvas.paste(cropped, (0, top_pad))
          cropped = canvas
      else:
        canvas = Image.new("RGB", (crop_size, crop_size), (255, 255, 255))
        paste_x = int((crop_size - width) * (pos_x_pct / 100.0))
        paste_y = int((crop_size - height) * (pos_y_pct / 100.0))
        canvas.paste(image, (paste_x, paste_y))
        cropped = canvas

      if crop_size <= height and cropped.size == (crop_size, crop_size):
        max_y = max(0, height - crop_size)
        top = int(max_y * (pos_y_pct / 100.0))
        left = (
            int(max(0, width - crop_size) * (pos_x_pct / 100.0))
            if width >= crop_size
            else 0
        )
        cropped = image.crop((left, top, left + crop_size, top + crop_size))

      cropped = cropped.resize((200, 200), Image.Resampling.LANCZOS)
      data_url = image_to_data_url(cropped, img_format="JPEG", quality=90)
      st.sidebar.markdown(
          f'<img src="{data_url}" class="avatar-circle-preview" alt="丸枠プレビュー">',
          unsafe_allow_html=True,
      )
      return data_url
    except Exception:
      bytes_data = uploaded_file.getvalue()
      encoded = base64.b64encode(bytes_data).decode("utf-8")
      return f"data:image/jpeg;base64,{encoded}"
  return default_url


# 各アイコンアップローダーの配置
yuuka_icon_file = st.sidebar.file_uploader(
    "ユウカのアイコン", type=["png", "jpg", "jpeg"], key="yuuka_up"
)
aoi_icon_file = st.sidebar.file_uploader(
    "アオイのアイコン", type=["png", "jpg", "jpeg"], key="aoi_up"
)
noa_icon_file = st.sidebar.file_uploader(
    "ノアのアイコン", type=["png", "jpg", "jpeg"], key="noa_up"
)
user_icon_file = st.sidebar.file_uploader(
    "自分のアイコン", type=["png", "jpg", "jpeg"], key="user_up"
)

if yuuka_icon_file is not None:
  st.session_state.yuuka_avatar = process_avatar_easy(
      yuuka_icon_file, st.session_state.yuuka_avatar, "yuuka"
  )
if aoi_icon_file is not None:
  st.session_state.aoi_avatar = process_avatar_easy(
      aoi_icon_file, st.session_state.aoi_avatar, "aoi"
  )
if noa_icon_file is not None:
  st.session_state.noa_avatar = process_avatar_easy(
      noa_icon_file, st.session_state.noa_avatar, "noa"
  )
if user_icon_file is not None:
  st.session_state.user_avatar = process_avatar_easy(
      user_icon_file, st.session_state.user_avatar, "user"
  )

# ベース画像（着せ替え・シーン生成用の元絵：トリミングなし）
st.sidebar.markdown("---")
st.sidebar.markdown("### 🎨 ベース画像設定（着せ替え・シーン用）")
st.sidebar.caption(
    "トリミングなしでそのまま保持します。差し替えでキャラ変更も可能。"
)

yuuka_base_file = st.sidebar.file_uploader(
    "ユウカのベース画像", type=["png", "jpg", "jpeg"], key="yuuka_base_up"
)
aoi_base_file = st.sidebar.file_uploader(
    "アオイのベース画像", type=["png", "jpg", "jpeg"], key="aoi_base_up"
)
noa_base_file = st.sidebar.file_uploader(
    "ノアのベース画像", type=["png", "jpg", "jpeg"], key="noa_base_up"
)

if yuuka_base_file is not None:
  st.session_state.yuuka_base_image = image_to_data_url(
      Image.open(yuuka_base_file), img_format="JPEG", quality=92
  )
if aoi_base_file is not None:
  st.session_state.aoi_base_image = image_to_data_url(
      Image.open(aoi_base_file), img_format="JPEG", quality=92
  )
if noa_base_file is not None:
  st.session_state.noa_base_image = image_to_data_url(
      Image.open(noa_base_file), img_format="JPEG", quality=92
  )

for label, key_name in [
    ("ユウカ", "yuuka_base_image"),
    ("アオイ", "aoi_base_image"),
    ("ノア", "noa_base_image"),
]:
  if st.session_state.get(key_name):
    st.sidebar.caption(f"✅ {label}のベース画像：登録済み")


def get_character_avatar(char_name):
  c_name = str(char_name).strip()
  if "アオイ" in c_name:
    return st.session_state.aoi_avatar
  elif "ノア" in c_name:
    return st.session_state.noa_avatar
  elif "ユウカ" in c_name:
    return st.session_state.yuuka_avatar
  else:
    return st.session_state.yuuka_avatar


def get_character_base_image(char_name):
  c_name = str(char_name).strip()
  if "アオイ" in c_name:
    return st.session_state.aoi_base_image
  elif "ノア" in c_name:
    return st.session_state.noa_base_image
  elif "ユウカ" in c_name:
    return st.session_state.yuuka_base_image
  else:
    return st.session_state.yuuka_base_image


if st.sidebar.button("🗑️ チャット履歴をクリア"):
  st.session_state.messages = []
  st.rerun()

if "messages" not in st.session_state:
  st.session_state.messages = []


def parse_ai_items(content):
  raw_content = str(content)
  parsed_list = []
  try:
    start_idx = raw_content.find("[")
    end_idx = raw_content.rfind("]")
    if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
      json_str = raw_content[start_idx : end_idx + 1]
      parsed_list = json.loads(json_str)
  except Exception:
    pass

  if not isinstance(parsed_list, list) or not parsed_list:
    try:
      cleaned = re.sub(
          r"<think>.*?</think>", "", raw_content, flags=re.DOTALL
      )
      start_idx = cleaned.find("{")
      end_idx = cleaned.rfind("}")
      if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
        json_str = cleaned[start_idx : end_idx + 1]
        single_parsed = json.loads(json_str)
        if isinstance(single_parsed, dict):
          parsed_list = [single_parsed]
    except Exception:
      pass

  if not parsed_list:
    cleaned = re.sub(
        r"<think>.*?</think>", "", raw_content, flags=re.DOTALL
    ).strip()
    detected_name = "ユウカ"
    if "アオイ" in cleaned:
      detected_name = "アオイ"
    elif "ノア" in cleaned:
      detected_name = "ノア"
    parsed_list = [{"Name": detected_name, "message": cleaned, "Image": ""}]

  return parsed_list


def call_fal_image_edit(
    base_image_data_url: str,
    scene_prompt: str,
    api_key_val: str,
    endpoint_url: str,
) -> str:
  """ベース画像(Data URL)とシーン描写をfal.aiの画像編集APIへ送り、生成画像URLを返す"""
  if not base_image_data_url or not api_key_val or not endpoint_url:
    return ""

  headers = {
      "Authorization": f"Key {api_key_val.strip()}",
      "Content-Type": "application/json",
  }
  payload = {
      "image_url": base_image_data_url,
      "prompt": (
          f"{scene_prompt}, keep the exact same character face, hairstyle, "
          "hair color, and identity as the reference image, 2d anime style"
      ),
  }

  try:
    res = requests.post(
        endpoint_url.strip(), headers=headers, json=payload, timeout=90
    )
    if res.status_code == 200:
      data = res.json()
      images = data.get("images")
      if isinstance(images, list) and images:
        first = images[0]
        if isinstance(first, dict) and first.get("url"):
          return str(first["url"])
        if isinstance(first, str):
          return first
      for key_name in ("image_url", "output", "url"):
        if isinstance(data.get(key_name), str) and data.get(key_name):
          return str(data[key_name])
  except Exception:
    pass
  return ""


def build_image_url(
    detected_name,
    custom_img,
    fixed_seed=None,
    fal_key_val="",
    fal_endpoint_val="",
):
  if not custom_img:
    return ""

  clean_val = str(custom_img).strip()
  clean_val = re.sub(r"^\[.*?\]\((.*?)\)$", r"\1", clean_val)
  clean_val = clean_val.strip('"').strip("'").rstrip("}").strip()

  if clean_val.startswith("http") or clean_val.startswith("data:"):
    return clean_val.split(" ")[0]

  c_name = str(detected_name).strip()
  base_img = get_character_base_image(c_name)

  # ベース画像＆fal.aiキーがある場合は参照画像付き編集を優先
  if base_img and fal_key_val and fal_endpoint_val:
    edited_url = call_fal_image_edit(
        base_img, clean_val, fal_key_val, fal_endpoint_val
    )
    if edited_url:
      return edited_url

  # 未設定・失敗時は従来のPollinations URLへフォールバック
  anime_2d_base = (
      "2d anime illustration, crisp dark outlines, cel shaded anime, "
      "big expressive anime eyes, soft blush, warm cozy lighting, "
      "not 3d, not realistic"
  )
  if base_img:
    combined_prompt = (
        f"{clean_val}, {anime_2d_base}, consistent character appearance"
    )
  else:
    if "アオイ" in c_name:
      char_base = (
          f"{anime_2d_base}, Japanese woman, short dark bob hair, purple eyes"
      )
    elif "ノア" in c_name:
      char_base = (
          f"{anime_2d_base}, Japanese half woman, long dark purple half-up hair,"
          " purple eyes"
      )
    else:
      char_base = (
          f"{anime_2d_base}, Japanese woman, long wavy brown hair, flower hair"
          " clip, amber eyes"
      )
    combined_prompt = f"{clean_val}, {char_base}"

  encoded_prompt = urllib.parse.quote(combined_prompt)
  seed_val = (
      fixed_seed if fixed_seed is not None else random.randint(1, 999999999)
  )
  return (
      f"https://image.pollinations.ai/prompt/{encoded_prompt}"
      f"?width=800&height=600&nologo=true&seed={seed_val}"
  )


def prepare_ai_message_record(content, fal_key_val="", fal_endpoint_val=""):
  parsed_list = parse_ai_items(content)
  items_data = []

  for idx, item in enumerate(parsed_list):
    if not isinstance(item, dict):
      continue
    detected_name = str(item.get("Name", item.get("name", "ユウカ"))).strip()
    display_text = str(
        item.get("message", item.get("text", item.get("content", "")))
    ).strip()
    if not display_text:
      display_text = str(item)

    for marker in ["👗", "✨", "📍", "Time:", "Outfit:"]:
      if marker in display_text:
        display_text = display_text.split(marker)[0].strip()

    custom_img = (
        item.get("Image", "")
        or item.get("image", "")
        or item.get("image_prompt", "")
    )
    img_url = ""
    if idx == 0 and custom_img:
      img_url = build_image_url(
          detected_name,
          custom_img,
          fixed_seed=random.randint(1, 999999999),
          fal_key_val=fal_key_val,
          fal_endpoint_val=fal_endpoint_val,
      )

    items_data.append({
        "name": detected_name,
        "text": display_text,
        "image_url": img_url,
    })

  return {"role": "ai", "items": items_data}


def render_prepared_ai_message(msg):
  for item in msg.get("items", []):
    detected_name = item.get("name", "ユウカ")
    display_text = item.get("text", "")
    image_url = item.get("image_url", "")
    current_avatar = get_character_avatar(detected_name)
    img_html = (
        f'<div class="chat-img-container"><img src="{image_url}"'
        f' class="chat-img" onerror="this.style.display=\'none\';"></div>'
        if image_url
        else ""
    )
    st.markdown(
        f"""
        <div class="chat-row ai">
            <img src="{current_avatar}" class="avatar">
            <div class="bubble-container">
                <div class="sender-name">{detected_name}</div>
                <div class="bubble">{img_html}{display_text}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# 過去のメッセージの描画
for msg in st.session_state.messages:
  if msg["role"] == "user":
    st.markdown(
        f"""
        <div class="chat-row user">
            <img src="{st.session_state.user_avatar}" class="avatar">
            <div class="bubble-container">
                <div class="sender-name">あなた</div>
                <div class="bubble">{msg["content"]}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
  else:
    render_prepared_ai_message(msg)

# チャット入力
if prompt := st.chat_input("メッセージを入力... (ユウカ、アオイ、ノアなど)"):
  if not api_key:
    st.sidebar.error("左側のメニューからDify APIキーを入力してください。")
  else:
    st.session_state.messages.append({"role": "user", "content": prompt})
    st.markdown(
        f"""
        <div class="chat-row user">
            <img src="{st.session_state.user_avatar}" class="avatar">
            <div class="bubble-container">
                <div class="sender-name">あなた</div>
                <div class="bubble">{prompt}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "inputs": {},
        "query": prompt,
        "response_num": 1,
        "response_mode": "blocking",
        "user": "toshi-user",
    }

    try:
      with st.spinner("考えています...（応答中）"):
        response = requests.post(
            f"{api_base_url}/chat-messages", headers=headers, json=payload
        )
      if response.status_code == 200:
        res_data = response.json()
        answer = res_data.get("answer", "（応答がありませんでした）")
        ai_record = prepare_ai_message_record(
            answer,
            fal_key_val=fal_api_key,
            fal_endpoint_val=fal_endpoint,
        )
        st.session_state.messages.append(ai_record)
        st.rerun()
      else:
        st.error(
            f"APIエラーが発生しました (ステータスコード:"
            f" {response.status_code}): {response.text}"
        )
    except Exception as e:
      st.error(f"通信エラーが発生しました: {e}")
