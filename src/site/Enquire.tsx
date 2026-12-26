import { useEffect, useRef, useState } from 'react';
import { bill, encode, euro, reference, resolve, type Config } from '../lib/configure';

const CHECK = {
  name: (v: string) => (v.trim().length < 2 ? 'Enter your name.' : undefined),
  email: (v: string) => (/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(v.trim()) ? undefined : 'Enter an email address, such as name@example.com.'),
};

export default function Enquire({ config }: { config: Config }) {
  const [errors, setErrors] = useState<{ name?: string; email?: string }>({});
  const [sent, setSent] = useState<{ name: string; watch: string; ref: string } | null>(null);
  const again = useRef(false);
  const thanks = useRef<HTMLDivElement>(null);
  const r = resolve(config);
  useEffect(() => {
    if (sent) thanks.current?.focus();
    else if (again.current) document.getElementById('f-name')?.focus();
    again.current = false;
  }, [sent]);
  // another watch is another enquiry
  const which = encode(config);
  useEffect(() => setSent(null), [which]);
  /** A complaint is withdrawn as soon as it is answered; new ones wait for Send. */
  const recheck = (field: 'name' | 'email') => (e: React.ChangeEvent<HTMLInputElement>) => {
    const ok = errors[field] && !CHECK[field](e.target.value);
    if (ok) setErrors((x) => ({ ...x, [field]: undefined }));
  };

  const submit = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    const data = new FormData(form);
    const name = String(data.get('name') ?? '').trim();
    const email = String(data.get('email') ?? '').trim();
    const next = { name: CHECK.name(name), email: CHECK.email(email) };
    setErrors(next);
    if (next.name || next.email) return form.querySelector<HTMLElement>(next.name ? '#f-name' : '#f-email')?.focus();
    // front end only: nothing leaves the page
    setSent({ name: name.split(/\s+/)[0], watch: r.base.name, ref: reference(r) });
  };

  return (
    <section className="enquire" id="enquire" data-tone="light" aria-labelledby="enquire-h">
      <div className="enquire-lead">
        <h2 id="enquire-h">Write to us</h2>
        <p>Every watch is built to order. This one would take about {bill(r).weeks} weeks, and one of the people who would make it would answer.</p>
        <p>The workshop is imagined in the Oltrarno, on the south bank of the river in Florence. There is no address to visit.</p>
      </div>
      {sent ? (
        <div className="thanks" ref={thanks} tabIndex={-1} role="status">
          <h3>Thank you, {sent.name}.</h3>
          <p>
            In a real workshop your note would now be on its way to Florence, with the {sent.watch} ({sent.ref}) at the top. Valdarno is a concept, so it stops here: nothing was sent and nothing was stored.
          </p>
          <button type="button" className="go" onClick={() => ((again.current = true), setSent(null))}>
            Write another
          </button>
        </div>
      ) : (
        <form onSubmit={submit} noValidate>
          <p className="about">
            About the <strong>{r.base.name}</strong> in {r.metal.metal === 'gold' ? 'yellow gold' : 'steel'}, {r.dial.name.toLowerCase()} dial, {r.hands.name.toLowerCase()} hands, {r.strap.name.toLowerCase()}
            {r.engraving ? `, engraved “${r.engraving}”` : ''}. <span className="num">{euro(bill(r).total)}</span>
          </p>
          <p className="is-wide form-note">This is a concept site. The form checks what you write and stops there; nothing is sent.</p>
          <div className="field">
            <label htmlFor="f-name">Name</label>
            <input id="f-name" name="name" autoComplete="name" required onChange={recheck('name')} aria-invalid={!!errors.name} aria-describedby={errors.name && 'e-name'} />
            {errors.name && <p id="e-name">{errors.name}</p>}
          </div>
          <div className="field">
            <label htmlFor="f-email">Email</label>
            <input id="f-email" name="email" type="email" autoComplete="email" required onChange={recheck('email')} aria-invalid={!!errors.email} aria-describedby={errors.email && 'e-email'} />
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
          </div>
        </form>
      )}
    </section>
  );
}
