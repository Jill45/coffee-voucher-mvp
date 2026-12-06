"use client";

import { FormEvent, useRef, useState } from "react";

import {
  dateInputToExpiryIso,
  defaultExpiryDate,
  formatExpiryDate,
} from "./date-utils";

type Voucher = {
  voucher_id: number;
  purchase_id: number;
  merchant_id: number;
  user_id: number;
  product_name: string;
  purchased_cups: number;
  remaining_cups: number;
  expires_at: string;
  status: string;
};

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000";

async function responseError(response: Response) {
  const body = await response.json().catch(() => null);
  if (typeof body?.detail === "string") {
    return body.detail;
  }
  return "操作失敗，請稍後再試。";
}

function voucherStatusLabel(status: string) {
  const labels: Record<string, string> = {
    active: "可核銷",
    expired: "已過期",
    exhausted: "已用罄",
  };
  return labels[status] ?? status;
}

export default function Home() {
  const [merchantId, setMerchantId] = useState("1");
  const [userId, setUserId] = useState("1");
  const [productName, setProductName] = useState("美式咖啡");
  const [purchasedCups, setPurchasedCups] = useState("10");
  const [expiresAt, setExpiresAt] = useState(defaultExpiryDate);
  const [vouchers, setVouchers] = useState<Voucher[]>([]);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [redeemingVoucherId, setRedeemingVoucherId] = useState<number | null>(null);
  const redemptionKeys = useRef<Record<number, string>>({});

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setIsLoading(true);
    setError("");
    setMessage("");

    try {
      const createResponse = await fetch(
        `${API_BASE_URL}/merchants/${Number(merchantId)}/purchases`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            user_id: Number(userId),
            product_name: productName,
            purchased_cups: Number(purchasedCups),
            expires_at: dateInputToExpiryIso(expiresAt),
          }),
        },
      );

      if (!createResponse.ok) {
        throw new Error(await responseError(createResponse));
      }

      const created: Voucher = await createResponse.json();
      const listResponse = await fetch(
        `${API_BASE_URL}/users/${Number(userId)}/vouchers`,
      );
      if (!listResponse.ok) {
        throw new Error(await responseError(listResponse));
      }

      const list = (await listResponse.json()) as { items: Voucher[] };
      setVouchers(list.items);
      setMessage(
        `已建立 Purchase #${created.purchase_id} 與 Voucher #${created.voucher_id}`,
      );
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : "操作失敗，請稍後再試。",
      );
    } finally {
      setIsLoading(false);
    }
  }

  async function handleLookup() {
    setIsLoading(true);
    setError("");
    setMessage("");

    try {
      const listResponse = await fetch(
        `${API_BASE_URL}/users/${Number(userId)}/vouchers`,
      );
      if (!listResponse.ok) {
        throw new Error(await responseError(listResponse));
      }

      const list = (await listResponse.json()) as { items: Voucher[] };
      setVouchers(list.items);
      setMessage(`已查詢 ${list.items.length} 張寄杯`);
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : "查詢失敗，請稍後再試。",
      );
    } finally {
      setIsLoading(false);
    }
  }

  async function handleRedeem(voucher: Voucher) {
    setRedeemingVoucherId(voucher.voucher_id);
    setError("");
    setMessage("");

    const idempotencyKey =
      redemptionKeys.current[voucher.voucher_id] ?? crypto.randomUUID();
    redemptionKeys.current[voucher.voucher_id] = idempotencyKey;

    try {
      const response = await fetch(
        `${API_BASE_URL}/merchants/${voucher.merchant_id}/vouchers/${voucher.voucher_id}/redemptions`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "Idempotency-Key": idempotencyKey,
          },
          body: "{}",
        },
      );

      if (!response.ok) {
        const message = await responseError(response);
        delete redemptionKeys.current[voucher.voucher_id];
        throw new Error(message);
      }

      const redemption = (await response.json()) as {
        remaining_cups: number;
        status: string;
      };
      delete redemptionKeys.current[voucher.voucher_id];

      const listResponse = await fetch(
        `${API_BASE_URL}/users/${voucher.user_id}/vouchers`,
      );
      if (listResponse.ok) {
        const list = (await listResponse.json()) as { items: Voucher[] };
        setVouchers(list.items);
        setMessage(`已核銷 1 杯，剩餘 ${redemption.remaining_cups} 杯`);
      } else {
        setVouchers((current) =>
          current.map((item) =>
            item.voucher_id === voucher.voucher_id
              ? {
                  ...item,
                  remaining_cups: redemption.remaining_cups,
                  status: redemption.status,
                }
              : item,
          ),
        );
        setMessage("已核銷 1 杯，但重新查詢失敗；畫面已更新本次結果。");
      }
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : "核銷失敗，請稍後再試。",
      );
    } finally {
      setRedeemingVoucherId(null);
    }
  }

  return (
    <main className="min-h-screen bg-stone-100 px-4 py-8 text-stone-900 sm:px-6">
      <div className="mx-auto flex w-full max-w-2xl flex-col gap-6">
        <header>
          <p className="text-sm font-medium text-amber-700">Coffee Voucher MVP</p>
          <h1 className="mt-2 text-3xl font-semibold tracking-tight">建立寄杯</h1>
          <p className="mt-2 text-stone-600">
            建立 10 杯寄杯後，立即查詢消費者看到的剩餘杯數。
          </p>
        </header>

        <form
          onSubmit={handleSubmit}
          className="flex flex-col gap-4 rounded-2xl bg-white p-5 shadow-sm sm:p-6"
        >
          <label className="flex flex-col gap-2 text-sm font-medium">
            店家 ID
            <input
              className="min-h-12 rounded-xl border border-stone-300 px-3 text-base"
              type="number"
              min="1"
              required
              value={merchantId}
              onChange={(event) => setMerchantId(event.target.value)}
            />
          </label>
          <label className="flex flex-col gap-2 text-sm font-medium">
            消費者 ID
            <input
              className="min-h-12 rounded-xl border border-stone-300 px-3 text-base"
              type="number"
              min="1"
              required
              value={userId}
              onChange={(event) => setUserId(event.target.value)}
            />
          </label>
          <button
            className="min-h-12 rounded-xl border border-stone-300 px-4 text-base font-semibold text-stone-900 disabled:cursor-not-allowed disabled:opacity-60"
            type="button"
            disabled={isLoading}
            onClick={handleLookup}
          >
            {isLoading ? "查詢中…" : "查詢寄杯"}
          </button>
          <label className="flex flex-col gap-2 text-sm font-medium">
            商品名稱
            <input
              className="min-h-12 rounded-xl border border-stone-300 px-3 text-base"
              required
              value={productName}
              onChange={(event) => setProductName(event.target.value)}
            />
          </label>
          <label className="flex flex-col gap-2 text-sm font-medium">
            購買杯數
            <input
              className="min-h-12 rounded-xl border border-stone-300 px-3 text-base"
              type="number"
              min="1"
              required
              value={purchasedCups}
              onChange={(event) => setPurchasedCups(event.target.value)}
            />
          </label>
          <label className="flex flex-col gap-2 text-sm font-medium">
            到期日
            <input
              className="min-h-12 rounded-xl border border-stone-300 px-3 text-base"
              type="date"
              required
              value={expiresAt}
              onChange={(event) => setExpiresAt(event.target.value)}
            />
          </label>
          <button
            className="min-h-12 rounded-xl bg-amber-700 px-4 text-base font-semibold text-white disabled:cursor-not-allowed disabled:opacity-60"
            type="submit"
            disabled={isLoading}
          >
            {isLoading ? "建立中…" : "建立寄杯並查詢"}
          </button>
          {message && (
            <p aria-live="polite" className="text-sm text-emerald-700">
              {message}
            </p>
          )}
          {error && (
            <p role="alert" className="text-sm text-red-700">
              {error}
            </p>
          )}
        </form>

        <section aria-live="polite" className="flex flex-col gap-4">
          <h2 className="text-xl font-semibold">消費者的寄杯</h2>
          {vouchers.length === 0 ? (
            <p className="rounded-2xl bg-white p-5 text-stone-600 shadow-sm">
              建立寄杯後，這裡會顯示查詢結果。
            </p>
          ) : (
            vouchers.map((voucher) => (
              <article
                key={voucher.voucher_id}
                className="rounded-2xl bg-white p-5 shadow-sm sm:p-6"
              >
                <p className="text-sm text-stone-600">{voucher.product_name}</p>
                <p className="mt-2 text-5xl font-semibold tracking-tight text-amber-700">
                  {voucher.remaining_cups}
                  <span className="ml-2 text-xl font-medium text-stone-700">
                    杯剩餘
                  </span>
                </p>
                <dl className="mt-5 grid grid-cols-2 gap-3 text-sm">
                  <div>
                    <dt className="text-stone-500">原始杯數</dt>
                    <dd className="font-medium">{voucher.purchased_cups} 杯</dd>
                  </div>
                  <div>
                    <dt className="text-stone-500">狀態</dt>
                    <dd className="font-medium">
                      {voucherStatusLabel(voucher.status)}
                    </dd>
                  </div>
                  <div className="col-span-2">
                    <dt className="text-stone-500">到期日</dt>
                    <dd className="font-medium">
                      {formatExpiryDate(voucher.expires_at)}
                    </dd>
                  </div>
                </dl>
                <button
                  className="mt-5 min-h-12 w-full rounded-xl bg-stone-900 px-4 text-base font-semibold text-white disabled:cursor-not-allowed disabled:opacity-50"
                  type="button"
                  disabled={
                    isLoading ||
                    redeemingVoucherId === voucher.voucher_id ||
                    voucher.status !== "active" ||
                    voucher.remaining_cups <= 0
                  }
                  onClick={() => handleRedeem(voucher)}
                >
                  {redeemingVoucherId === voucher.voucher_id
                    ? "核銷中…"
                    : "確認核銷 1 杯"}
                </button>
              </article>
            ))
          )}
        </section>
      </div>
    </main>
  );
}
