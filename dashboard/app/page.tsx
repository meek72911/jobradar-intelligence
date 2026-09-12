import { Faq, Features, FactualTailoring, FinalCta, Hero, LandingFooter, LandingNav, MetricsStrip, Pricing, Steps, Trust } from "../components/landing";

export default function Home() {
  return (
    <div className="landing light">
      <LandingNav />
      <Hero />
      <Features />
      <Steps />
      <FactualTailoring />
      <Trust />
      <MetricsStrip />
      <Pricing />
      <Faq />
      <FinalCta />
      <LandingFooter />
    </div>
  );
}
