import guide from "./tools.json";

/** The 8 MCP tools: what each does, what our server makes sure of, and what the AI can send.
 * A test compares this list with the real MCP server. */
export function Tools() {
  return (
    <div className="tools">
      {guide.map(({ group, tools }) => (
        <section key={group}>
          <h3>{group}</h3>
          {tools.map(({ name, what, check, inputs }) => (
            <article key={name}>
              <div>
                <code>{name}</code>
                <p>{what}</p>
                <p className="small">{check}</p>
              </div>
              {!Object.keys(inputs).length && <p className="small">No parameters.</p>}
              <dl>
                {Object.entries(inputs).map(([input, { about, needed }]) => (
                  <div key={input}>
                    <dt>
                      <code>{input}</code>
                      {needed && <span className="needed">needed</span>}
                    </dt>
                    <dd>{about}</dd>
                  </div>
                ))}
              </dl>
            </article>
          ))}
        </section>
      ))}
    </div>
  );
}
