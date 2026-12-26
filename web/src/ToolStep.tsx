import { type Dish, rupees } from "./api";
import type { ToolLine } from "./events";

const NAMES: Record<string, string> = {
  search_restaurants: "Searched the restaurants",
  get_menu: "Read a menu",
  add_to_cart: "Changed the cart",
  view_cart: "Looked at the cart",
  preview_order: "Prepared the order",
  place_order: "Placing the order",
  track_order: "Checked the order",
  cancel_order: "Cancelling the order",
};

type Ticket = {
  restaurant_name: string;
  items: Dish[];
  total_rupees: number;
  delivery_address: string;
};

/** One tool Genie used: what it did, and on a click exactly what was sent and answered. */
export function ToolStep({ line }: { line: ToolLine }) {
  const { text: name, inputs, answer } = line;
  const order = (answer?.order as Ticket | null) ?? undefined;
  const notInProfile = (answer?.not_in_your_profile as string[] | undefined) ?? [];
  const preview = answer?.confirmation_id ? (answer as unknown as Ticket) : undefined;
  return (
    <>
      <details className={answer?.error ? "step refused" : "step"}>
        <summary>
          {NAMES[name] ?? name}
          {answer && <span>{summary(answer)}</span>}
        </summary>
        {inputs && (
          <pre>
            {name} {JSON.stringify(inputs, null, 2)}
          </pre>
        )}
        {answer && <pre>{JSON.stringify(answer, null, 2)}</pre>}
      </details>
      {notInProfile.length > 0 && (
        <p className="reminder">
          Not in your profile: {notInProfile.join(", ").replaceAll("_", " ")}. Genie left these out
          of this search, but the cart checks only your profile. Please add them there.
        </p>
      )}
      {preview && <OrderTicket title="Your order" ticket={preview} />}
      {order && <OrderTicket title="Order placed" ticket={order} />}
    </>
  );
}

function summary(answer: Record<string, unknown>): string {
  if (typeof answer.error === "string") return answer.error;
  if (typeof answer.total_restaurants === "number") {
    const found = `${answer.total_restaurants} match`;
    return answer.hidden_dishes ? `${found}, ${answer.hidden_dishes} unsafe dishes hidden` : found;
  }
  if (Array.isArray(answer.dishes)) return `${answer.dishes.length} dishes`;
  if (answer.order_placed === false) return "needs one more yes";
  if (typeof answer.status === "string") return answer.status.toLowerCase().replaceAll("_", " ");
  if (typeof answer.total_rupees === "number") return rupees(answer.total_rupees);
  return "";
}

function OrderTicket({ title, ticket }: { title: string; ticket: Ticket }) {
  return (
    <section className="ticket" aria-label={title}>
      <h2>{title}</h2>
      <p>{ticket.restaurant_name}</p>
      <ul>
        <Dishes items={ticket.items} />
      </ul>
      <p className="total">
        <span>Total</span>
        <span>{rupees(ticket.total_rupees)}</span>
      </p>
      <p>To {ticket.delivery_address}</p>
    </section>
  );
}

export function Dishes({ items }: { items: Dish[] }) {
  return items.map((item) => (
    <li key={item.dish_id}>
      <span>
        {item.quantity} × {item.name}
      </span>
      <span>{rupees(item.quantity * item.price_rupees)}</span>
    </li>
  ));
}
