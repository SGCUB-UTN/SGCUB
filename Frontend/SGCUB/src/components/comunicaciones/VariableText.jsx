import { splitVariables } from './mailVariables'

export default function VariableText({ text }) {
  return splitVariables(text).map((part, index) => (part.variable ? (
    <span key={index} className="rounded bg-primary/10 px-1 font-mono text-primary">{part.text}</span>
  ) : (
    part.text
  )))
}
