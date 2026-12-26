import { useEffect, useRef, useState } from 'react';
import { bill, euro, reference, resolve, type Config } from '../lib/configure';

export default function Enquire({ config }: { config: Config }) {
  const [errors, setErrors] = useState<{ name?: string; email?: string }>({});
  const [sent, setSent] = useState<string | null>(null);
  const thanks = useRef<HTMLDivElement>(null);
  const r = resolve(config);
  useEffect(() => {
    if (sent) thanks.current?.focus();
  }, [sent]);

  const submit = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    const data = new FormData(form);
    const name = String(data.get('name') ?? '').trim();
    const email = String(data.get('email') ?? '').trim();
    const next: typeof errors = {};
    if (name.length < 2) next.name = 'Enter your name.';
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email)) next.email = 'Enter an email address, such as name@example.com.';
    setErrors(next);
    if (next.name || next.email) return form.querySelector<HTMLElement>(next.name ? '#f-name' : '#f-email')?.focus();
    // front end only: nothing leaves the page
    setSent(name.split(/\s+/)[0]);
  };

  return (
    <section className="enquire" id="enquire" data-tone="light" aria-labelledby="enquire-h">
      <div className="enquire-lead">
        <h2 id="enquire-h">Write to us</h2>
        <p>Every watch is built to order in about fourteen weeks. One of the people who would make yours will answer.</p>
        <p>
          Via dei Serragli 39r
          <br />
          50124 Firenze
          <br />
          Tuesday to Saturday, by appointment
        </p>
      </div>
      {sent ? (
        <div className="thanks" ref={thanks} tabIndex={-1} role="status">
          <h3>Thank you, {sent}.</h3>
          <p>
            In a real workshop your note would now be on its way to Florence, with the {r.base.name} ({reference(r)}) at the top. Valdarno is a concept, so it stops here: nothing was sent and nothing was stored.
          </p>
          <button type="button" className="go" onClick={() => setSent(null)}>
            Write another
          </button>
        </div>
      ) : (
        <form onSubmit={submit} noValidate>
          <p className="about">
            About the <strong>{r.base.name}</strong> in {r.metal.metal === 'gold' ? 'yellow gold' : 'steel'}, {r.dial.name.toLowerCase()} dial, {r.strap.name.toLowerCase()}
            {r.engraving ? `, engraved “${r.engraving}”` : ''}. <span className="num">{euro(bill(r).total)}</span>
          </p>
          <div className="field">
            <label htmlFor="f-name">Name</label>
            <input id="f-name" name="name" autoComplete="name" required aria-invalid={!!errors.name} aria-describedby={errors.name && 'e-name'} />
            {errors.name && <p id="e-name">{errors.name}</p>}
          </div>
          <div className="field">
            <label htmlFor="f-email">Email</label>
            <input id="f-email" name="email" type="email" autoComplete="email" required aria-invalid={!!errors.email} aria-describedby={errors.email && 'e-email'} />
            {errors.email && <p id="e-email">{errors.email}</p>}
          </div>
          <div className="field is-wide">
            <label htmlFor="f-note">Anything we should know (optional)</label>
            <textarea id="f-note" name="note" rows={3} />
          </div>
          <div className="is-wide enquire-end">
            <button type="submit" className="btn">
              Send
            </button>
            <p>This is a concept site. The form checks what you write and stops there; nothing is sent.</p>
          </div>
        </form>
      )}
    </section>
  );
}
