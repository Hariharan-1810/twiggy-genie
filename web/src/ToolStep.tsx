import { type Dish, rupees } from "./api";
import type { ToolLine } from "./events";
import { McpCall } from "./McpCall";

type Ticket = {
  restaurant_name: string;
  items: Dish[];
  total_rupees: number;
  delivery_address?: string;
  warning?: string | null;
};

/** What one MCP call means for the user: a note, or the order itself. */
export function ToolStep({ line }: { line: ToolLine }) {
  const { text: tool, inputs, answer } = line;
  const order = (answer?.order as Ticket | null) ?? undefined;
  const notInProfile = (answer?.not_in_your_profile as string[] | undefined) ?? [];
  const preview = answer?.confirmation_id ? (answer as unknown as Ticket) : undefined;
  return (
    <>
      <McpCall tool={tool} inputs={inputs} answer={answer} />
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

function OrderTicket({ title, ticket }: { title: string; ticket: Ticket }) {
  return (
    <section className="ticket" aria-label={title}>
      <h2>{title}</h2>
      <p>{ticket.restaurant_name}</p>
      <ul>
        <Dishes items={ticket.items} />
      </ul>
      <p className="sum">
        <span>Total</span>
        <span>{rupees(ticket.total_rupees)}</span>
      </p>
      {ticket.warning && <p className="over">{ticket.warning}</p>}
      {/* A saved chat doesn't keep the address. */}
      {ticket.delivery_address && <p>To {ticket.delivery_address}</p>}
    </section>
  );
}

function Dishes({ items }: { items: Dish[] }) {
  return items.map((item) => (
    <li key={item.dish_id}>
      <span>
        {item.quantity} × {item.name}
      </span>
      <span>{rupees(item.quantity * item.price_rupees)}</span>
    </li>
  ));
}
