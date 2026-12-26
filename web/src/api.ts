// Calls to our own server. The login cookie goes along by itself.

export type Profile = {
  email: string | null; // a guest has none
  diet: string;
  allergens: string[];
  city: string;
  address: string;
  budget: number;
};

export type Dish = { dish_id: string; name: string; quantity: number; price_rupees: number };

export type Cart = {
  restaurant_name: string | null;
  items: Dish[];
  total_rupees: number;
  eta_minutes: number | null;
  problems: string[];
};

export type Order = {
  order_id: string;
  placed_at: string;
  items: Dish[];
  restaurant_name: string;
  status: string;
  minutes_left: number;
  total_rupees: number;
};

export const rupees = (amount: number) => `₹${amount.toLocaleString("en-IN")}`;

/** The server said no. The message is safe to show. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

/** Sent to the whole page when the server doesn't know this login any more. */
export const LOGGED_OUT = "logged-out";

export async function call(method: string, path: string, body?: unknown): Promise<Response> {
  let reply: Response;
  try {
    reply = await fetch(`/api${path}`, {
      method,
      ...(body !== undefined && {
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }),
    });
  } catch {
    throw new ApiError(0, "Can't reach Twiggy. Check your internet and try again.");
  }
  if (reply.status === 401) dispatchEvent(new Event(LOGGED_OUT));
  if (!reply.ok) throw new ApiError(reply.status, await reason(reply));
  return reply;
}

async function reason(reply: Response): Promise<string> {
  const answer = await reply.json().catch(() => null);
  const detail = answer?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((one) => `${one.field}: ${one.message}`).join(". ");
  return "Twiggy has a problem right now. Please try again in a minute.";
}
