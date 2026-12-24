"""
ScholarPilot 企业微信 & 微信公众号官方消息加解密模块
用途：
- 严格遵循企业微信官方 AES-256-CBC（PKCS#7 32 字节块填充）规范与 SHA-1 验签逻辑；
- 同步提供微信公众号 / 测试号 SHA-1 验签与明文 XML 解析辅助函数。
"""

import base64
import hashlib
import os
import struct
from xml.etree import ElementTree as ET

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes


def sha1_sign(*parts: str) -> str:
    """按微信官方规范：把参数字典序排序后拼接字符串并计算 SHA-1 小写十六进制摘要。"""
    items = sorted(str(p or "") for p in parts)
    raw = "".join(items).encode("utf-8")
    return hashlib.sha1(raw).hexdigest()


def parse_xml_to_dict(xml_text: str) -> dict[str, str]:
    """安全解析微信/企业微信回调 XML 字符串为一级键值字典（不解析外部实体防 XXE）。"""
    root = ET.fromstring(xml_text)
    result: dict[str, str] = {}
    for child in root:
        result[child.tag] = child.text or ""
    return result


class WeComCryptoError(Exception):
    """企业微信回调签名校验或 AES 加解密异常。"""


class WeComCrypto:
    """企业微信回调消息加解密器（对应官方 WXBizMsgCrypt）。"""

    def __init__(self, token: str, encoding_aes_key: str, corp_id: str) -> None:
        self.token = (token or "").strip()
        self.corp_id = (corp_id or "").strip()
        raw_aes_key = (encoding_aes_key or "").strip()
        if len(raw_aes_key) != 43:
            raise WeComCryptoError("EncodingAESKey 长度必须为 43 位字符，请核对企业微信后台配置。")
        try:
            # 官方规范：43 位 Base64 末尾补 '=' 后解码为 32 字节 AES-256 密钥
            self.aes_key = base64.b64decode(raw_aes_key + "=")
        except Exception as exc:
            raise WeComCryptoError("EncodingAESKey 不是合法的 Base64 字符串。") from exc
        if len(self.aes_key) != 32:
            raise WeComCryptoError("解码后的 AES 密钥长度不是 32 字节。")
        self.iv = self.aes_key[:16]

    def verify_signature(self, msg_signature: str, timestamp: str, nonce: str, encrypted: str) -> None:
        """校验请求签名，防止第三方伪造回调请求。"""
        expected = sha1_sign(self.token, timestamp, nonce, encrypted)
        if expected != (msg_signature or "").strip():
            raise WeComCryptoError("企业微信回调签名校验失败（msg_signature 不匹配）。")

    def decrypt(self, encrypted_b64: str) -> str:
        """解密企业微信密文：Base64 解码 -> AES-256-CBC 解密 -> 去 PKCS7 填充 -> 拆长度与 CorpID。"""
        try:
            cipher_bytes = base64.b64decode(encrypted_b64)
            cipher = Cipher(algorithms.AES(self.aes_key), modes.CBC(self.iv))
            decryptor = cipher.decryptor()
            padded_plain = decryptor.update(cipher_bytes) + decryptor.finalize()

            # 企业微信采用 32 字节块（256 位）PKCS#7 填充
            unpadder = padding.PKCS7(256).unpadder()
            plain = unpadder.update(padded_plain) + unpadder.finalize()
        except Exception as exc:
            raise WeComCryptoError(f"密文解密失败：{exc}") from exc

        # 格式：[16字节随机数] + [4字节大端消息体长度] + [消息体UTF-8] + [receive_id]
        if len(plain) < 20:
            raise WeComCryptoError("解密后的数据长度异常。")
        msg_len = struct.unpack("!I", plain[16:20])[0]
        body_end = 20 + msg_len
        if body_end > len(plain):
            raise WeComCryptoError("解密消息长度越界。")

        xml_content = plain[20:body_end].decode("utf-8")
        receive_id = plain[body_end:].decode("utf-8", errors="ignore")
        if self.corp_id and receive_id and receive_id != self.corp_id:
            raise WeComCryptoError(f"企业 ID（CorpID）不匹配：期望 {self.corp_id}，实际 {receive_id}")
        return xml_content

    def encrypt(self, plain_text: str) -> str:
        """按企业微信格式打包并加密明文字符串。"""
        text_bytes = plain_text.encode("utf-8")
        corp_bytes = self.corp_id.encode("utf-8")
        raw = os.urandom(16) + struct.pack("!I", len(text_bytes)) + text_bytes + corp_bytes

        padder = padding.PKCS7(256).padder()
        padded = padder.update(raw) + padder.finalize()

        cipher = Cipher(algorithms.AES(self.aes_key), modes.CBC(self.iv))
        encryptor = cipher.encryptor()
        encrypted_bytes = encryptor.update(padded) + encryptor.finalize()
        return base64.b64encode(encrypted_bytes).decode("utf-8")

    def verify_url(self, msg_signature: str, timestamp: str, nonce: str, echostr: str) -> str:
        """响应企业微信后台首次保存回调 URL 时的 GET 握手验证。"""
        self.verify_signature(msg_signature, timestamp, nonce, echostr)
        return self.decrypt(echostr)

    def decrypt_xml_envelope(
        self, xml_body: str, msg_signature: str, timestamp: str, nonce: str
    ) -> dict[str, str]:
        """解析并解密企业微信 POST 推送的加密 XML 信封，返回内层消息字典。"""
        envelope = parse_xml_to_dict(xml_body)
        encrypted = envelope.get("Encrypt", "")
        if not encrypted:
            raise WeComCryptoError("回调 XML 中缺少 Encrypt 字段。")
        self.verify_signature(msg_signature, timestamp, nonce, encrypted)
        inner_xml = self.decrypt(encrypted)
        return parse_xml_to_dict(inner_xml)

    def encrypt_xml_reply(self, reply_xml: str, timestamp: str, nonce: str) -> str:
        """将回复 XML 打包成企业微信加密响应 XML。"""
        encrypted = self.encrypt(reply_xml)
        sig = sha1_sign(self.token, timestamp, nonce, encrypted)
        return (
            "<xml>"
            f"<Encrypt><![CDATA[{encrypted}]]></Encrypt>"
            f"<MsgSignature><![CDATA[{sig}]]></MsgSignature>"
            f"<TimeStamp>{timestamp}</TimeStamp>"
            f"<Nonce><![CDATA[{nonce}]]></Nonce>"
            "</xml>"
        )
