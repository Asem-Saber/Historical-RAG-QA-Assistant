import { Empty } from '../ui/Empty'

export function QualityPage() {
  return (
    <div className="h-full min-h-0 overflow-y-auto px-6 py-6 lg:px-10">
      <h1 className="font-read mb-6 text-3xl font-light">Quality</h1>
      <Empty
        title="Nothing is evaluated yet."
        note="Answers will be scored here once evaluation is in place."
      />
    </div>
  )
}
