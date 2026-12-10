// AI contribution: 50% or more
import { addSourcesHref } from '../router'

// Command, the home page. Only the "New intake" entry point exists so far.
export default function CommandPage({ canStartIntake }: { canStartIntake: boolean }) {
  return (
    <section className="placeholder">
      <h1 className="visually-hidden">Command</h1>
      {canStartIntake && (
        <a className="button button-primary" href={addSourcesHref()}>
          New intake
        </a>
      )}
    </section>
  )
}
