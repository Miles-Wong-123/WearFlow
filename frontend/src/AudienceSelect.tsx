import { audiences, type Audience } from './api'

export default function AudienceSelect({ value, onChange, disabled, label = '适用模特' }: {
  value: Audience | null
  onChange: (value: Audience) => void
  disabled?: boolean
  label?: string
}) {
  return <label className="audience-select">适用模特
    <select aria-label={label} value={value ?? ''} disabled={disabled}
      onChange={event => onChange(event.target.value as Audience)}>
      {!value && <option disabled value="">请选择</option>}
      {Object.entries(audiences).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
    </select>
  </label>
}
