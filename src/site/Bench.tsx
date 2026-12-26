import Scene, { type SceneId } from './Scene';

const CUTS: { id: SceneId; title: string; text: string; alt: string }[] = [
  { id: 'finish', title: 'Stripes', text: 'A turning lap is drawn across the bridge, a stripe at a time, and leaves a grain that curves one way and then the other. As the sun moves, one stripe lights and its neighbour goes dark.', alt: 'Extreme close-up of the back of the movement: broad striped bridges with polished edges, ruby bearings in gold settings, blue screws, and the balance with its blue spring.' },
  { id: 'blue', title: 'Blue', text: 'This is not paint. Steel heated to 290 °C grows a skin of oxide that looks blue. A second too long and it turns grey, and we start again.', alt: 'Extreme close-up of the blued steel hands of the Codice over its silver dial, the ridge of each hand dividing light from dark.' },
];

export default function Bench() {
  return (
    <section className="bench" id="bench" aria-labelledby="bench-h">
      <header className="statement" data-tone="light">
        <h2 id="bench-h">Finishing is most of the work.</h2>
        <p>A steel watch spends about fourteen weeks with us in the Oltrarno, a gold one about eighteen. Eleven people work here, at nine benches along one north window. The greater part of that time goes into surfaces the owner may never look at.</p>
      </header>
      {CUTS.map((c) => (
        <article className="cut" key={c.id} data-cut={c.id} data-tone="dark">
          <Scene id={c.id} alt={c.alt} />
          <div className="cut-copy">
            <h3>{c.title}</h3>
            <p>{c.text}</p>
          </div>
        </article>
      ))}
    </section>
  );
}
