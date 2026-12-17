/**
 * WhatsApp Cloud API (Meta Graph API) sender for one-time codes.
 *
 * Codes go out through an AUTHENTICATION-category message template — Meta only
 * allows business-initiated messages via approved templates, and authentication
 * templates are the ones built for OTPs (fixed security wording, copy-code
 * button). The code fills both the body variable {{1}} and the copy-code
 * button, which is why the same value appears twice in `components`.
 *
 * Nothing here logs the code or the access token.
 */

import { env } from '../config/env.js';

export class WhatsAppSendError extends Error {
  readonly status?: number;
  readonly metaCode?: number;

  constructor(message: string, options: { status?: number; metaCode?: number } = {}) {
    super(message);
    this.name = 'WhatsAppSendError';
    this.status = options.status;
    this.metaCode = options.metaCode;
  }
}

/** 03001234567 -> 923001234567 (E.164 without '+', as the Cloud API expects). */
export function toWhatsAppNumber(localPhone: string): string {
  const digits = localPhone.replace(/\D/g, '');
  if (digits.startsWith('0')) return `${env.whatsapp.countryCode}${digits.slice(1)}`;
  return digits;
}

/**
 * Send `code` to `localPhone` using the configured authentication template.
 * Resolves with the WhatsApp message id; throws WhatsAppSendError otherwise.
 *
 * A 200 from Meta means "accepted", not "delivered". Delivery status arrives
 * later on the webhook, which this backend does not need for OTPs: the user
 * simply requests a resend if nothing arrives.
 */
export async function sendWhatsAppOtp(localPhone: string, code: string): Promise<string> {
  const { accessToken, phoneNumberId, apiVersion, templateName, templateLanguage, requestTimeoutMs } =
    env.whatsapp;

  const url = `https://graph.facebook.com/${apiVersion}/${encodeURIComponent(phoneNumberId)}/messages`;

  const body = {
    messaging_product: 'whatsapp',
    recipient_type: 'individual',
    to: toWhatsAppNumber(localPhone),
    type: 'template',
    template: {
      name: templateName,
      language: { code: templateLanguage },
      components: [
        { type: 'body', parameters: [{ type: 'text', text: code }] },
        {
          type: 'button',
          sub_type: 'url',
          index: '0',
          parameters: [{ type: 'text', text: code }],
        },
      ],
    },
  };

  let response: Response;
  try {
    response = await fetch(url, {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${accessToken}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(requestTimeoutMs),
    });
  } catch (error) {
    throw new WhatsAppSendError(
      `WhatsApp request failed: ${error instanceof Error ? error.message : String(error)}`,
    );
  }

  const payload = (await response.json().catch(() => null)) as {
    messages?: { id?: string }[];
    error?: { message?: string; code?: number; error_data?: { details?: string } };
  } | null;

  if (!response.ok) {
    const err = payload?.error;
    const detail = err?.error_data?.details ?? err?.message ?? response.statusText;
    throw new WhatsAppSendError(`WhatsApp API ${response.status} (code ${err?.code ?? '?'}): ${detail}`, {
      status: response.status,
      metaCode: err?.code,
    });
  }

  return payload?.messages?.[0]?.id ?? '';
}
