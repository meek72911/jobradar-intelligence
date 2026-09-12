import { Faq, Features, FactualTailoring, FinalCta, Hero, LandingFooter, LandingNav, LandingShell, MetricsStrip, Pricing, Steps, Trust } from "../components/landing";

export default function Home() {
  return (
    <LandingShell>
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
    </LandingShell>
  );
}
