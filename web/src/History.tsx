import { useEffect, useState } from "react";
import { call, type Order, rupees } from "./api";
import { asRequest, inWords, isOver } from "./cards";

const when = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short" });

/** Past orders. Those still on their way are beside the chat. */
export function History({ onAsk }: { onAsk: (question: string) => void }) {
  const [orders, setOrders] = useState<Order[]>();
  const [problem, setProblem] = useState("");

  useEffect(() => {
    call("GET", "/orders")
      .then((reply) => reply.json())
      .then(setOrders)
      .catch((error: Error) => setProblem(error.message));
  }, []);

  const past = orders?.filter(isOver);
  const active = (orders?.length ?? 0) - (past?.length ?? 0);
  return (
    <main className="page">
      <h1>Past orders</h1>
      <p>
        {active > 0
          ? `${active} more on the way, beside the chat.`
          : "Delivered and cancelled orders end up here."}
      </p>
      {problem && (
        <p className="problem" role="alert">
          {problem}
        </p>
      )}
      {!past && !problem && <p className="empty">Looking…</p>}
      {past && !past.length && <p className="empty">Empty. Nothing has been delivered yet.</p>}
      <ul className="history">
        {past?.map((order) => (
          <li key={order.order_id} className="glass">
            <header>
              <h2>{order.restaurant_name}</h2>
              <span className={order.status === "DELIVERED" ? "stamp" : "stamp gone"}>
                {inWords(order.status)}
              </span>
            </header>
            <p className="small">{when.format(new Date(order.placed_at))}</p>
            <ul>
              {order.items.map((item) => (
                <li key={item.dish_id}>
                  {item.quantity} × {item.name}
                </li>
              ))}
            </ul>
            <div>
              <strong>{rupees(order.total_rupees)}</strong>
              <button onClick={() => onAsk(`Order again: ${asRequest(order)}`)}>Order again</button>
            </div>
          </li>
        ))}
      </ul>
    </main>
  );
}
