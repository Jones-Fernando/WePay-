import { Link, type Href } from "expo-router";
import {
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
  useWindowDimensions,
} from "react-native";
import { useAppTheme } from "@/hooks/useAppTheme";
import {
  LEGAL_DOCUMENTS,
  type LegalDocumentKey,
  type LegalSection,
} from "@/constants/legalDocuments";
import { LegalNavigation } from "@/components/LegalNavigation";
import { LegalHeader } from "@/components/LegalHeader";

type Props = {
  document: LegalDocumentKey;
};

function Section({ section, index }: { section: LegalSection; index: number }) {
  const colors = useAppTheme();
  const styles = createStyles(colors);

  return (
    <View style={styles.section}>
      <Text
        accessibilityRole="header"
        aria-level={2}
        style={styles.sectionTitle}
      >
        <Text style={styles.sectionNumber}>
          {String(index + 1).padStart(2, "0")}
        </Text>
        {"  "}
        {section.title}
      </Text>
      {section.paragraphs?.map((paragraph) => (
        <Text key={paragraph} style={styles.paragraph}>
          {paragraph}
        </Text>
      ))}
      {section.items?.map((item) => (
        <View key={item} style={styles.listItem}>
          <Text style={styles.bullet} aria-hidden>
            •
          </Text>
          <Text style={styles.paragraph}>{item}</Text>
        </View>
      ))}
    </View>
  );
}

export default function LegalDocument({ document }: Props) {
  const colors = useAppTheme();
  const { width } = useWindowDimensions();
  const styles = createStyles(colors, width);
  const content = LEGAL_DOCUMENTS[document];

  return (
    <View style={styles.page}>
      <ScrollView
        contentContainerStyle={styles.scrollContent}
        showsVerticalScrollIndicator={false}
      >
        <View style={styles.shell}>
          <LegalHeader />

          <View style={styles.readingIndex}>
            <View style={styles.readingIndexText}>
              <Text style={styles.kicker}>CENTRO DE TRANSPARÊNCIA</Text>
              <Text style={styles.documentNumber}>{content.eyebrow}</Text>
            </View>
            <LegalNavigation active={document} compact />
          </View>

          <View style={styles.document}>
            <Text
              accessibilityRole="header"
              aria-level={1}
              style={styles.title}
            >
              {content.title}
            </Text>
            <Text style={styles.summary}>{content.summary}</Text>
            <Text style={styles.updated}>Última atualização: 30 de novembro de 2026</Text>

            <View style={styles.rule} />
            {content.sections.map((section, index) => (
              <Section
                key={section.title}
                section={section}
                index={index}
              />
            ))}

            <View style={styles.footer}>
              <View style={styles.footerRule} />
              <Text style={styles.footerLabel}>CANAIS DE CONTATO</Text>
              <Link
                href={"mailto:wepayfinanceapp@gmail.com" as Href}
                asChild
              >
                <Pressable
                  accessibilityRole="link"
                  accessibilityLabel="Enviar e-mail para wepayfinanceapp@gmail.com"
                  style={({ pressed }) => pressed && styles.pressed}
                >
                  <Text style={styles.footerEmail}>
                    wepayfinanceapp@gmail.com
                  </Text>
                </Pressable>
              </Link>
              <LegalNavigation />
            </View>
          </View>
        </View>
      </ScrollView>
    </View>
  );
}

const createStyles = (
  colors: ReturnType<typeof useAppTheme>,
  width = 900,
) =>
  StyleSheet.create({
    page: {
      flex: 1,
      backgroundColor: colors.fundo,
    },
    scrollContent: {
      paddingHorizontal: width < 600 ? 18 : 32,
      paddingTop: width < 600 ? 16 : 28,
      paddingBottom: 52,
    },
    shell: {
      width: "100%",
      maxWidth: 900,
      alignSelf: "center",
    },
    readingIndex: {
      marginTop: width < 600 ? 18 : 24,
      paddingHorizontal: width < 600 ? 16 : 20,
      paddingVertical: width < 600 ? 16 : 18,
      borderWidth: 1,
      borderColor: colors.borda,
      borderLeftWidth: 3,
      borderLeftColor: colors.principal,
      backgroundColor: colors.fundoElevado,
      flexDirection: width < 600 ? "column" : "row",
      alignItems: width < 600 ? "flex-start" : "center",
      justifyContent: "space-between",
      gap: width < 600 ? 12 : 16,
    },
    readingIndexText: {
      gap: 4,
    },
    kicker: {
      color: colors.textoPositivoSuave,
      fontSize: 10,
      fontWeight: "800",
      letterSpacing: 1.2,
    },
    documentNumber: {
      color: colors.textoSecundarioSuave,
      fontSize: 11,
      fontWeight: "700",
      letterSpacing: 0.5,
    },
    document: {
      maxWidth: 900,
      width: "100%",
      alignSelf: "center",
      paddingTop: width < 600 ? 30 : 43,
    },
    title: {
      color: colors.texto,
      fontSize: width < 600 ? 34 : 43,
      lineHeight: width < 600 ? 41 : 51,
      fontWeight: "800",
      letterSpacing: -1.35,
    },
    summary: {
      color: colors.textoSecundario,
      fontSize: width < 600 ? 16 : 18,
      lineHeight: width < 600 ? 25 : 29,
      marginTop: 13,
      maxWidth: 730,
    },
    updated: {
      color: colors.textoSecundarioSuave,
      fontSize: 12,
      lineHeight: 18,
      marginTop: 18,
    },
    rule: {
      height: 1,
      backgroundColor: colors.borda,
      marginTop: 28,
      marginBottom: 7,
    },
    section: {
      paddingTop: 23,
      paddingBottom: 3,
    },
    sectionTitle: {
      color: colors.texto,
      fontSize: 19,
      lineHeight: 27,
      fontWeight: "700",
      letterSpacing: -0.25,
      marginBottom: 8,
    },
    sectionNumber: {
      color: colors.textoPositivoSuave,
      fontSize: 12,
      fontWeight: "800",
      letterSpacing: 0.4,
    },
    paragraph: {
      color: colors.textoSecundario,
      fontSize: width < 600 ? 15 : 16,
      lineHeight: width < 600 ? 25 : 27,
      marginBottom: 11,
      flexShrink: 1,
    },
    listItem: {
      flexDirection: "row",
      alignItems: "flex-start",
      gap: 10,
      paddingLeft: 2,
    },
    bullet: {
      color: colors.textoPositivoSuave,
      fontSize: 17,
      lineHeight: 27,
    },
    footer: {
      alignItems: "center",
      paddingTop: 27,
      gap: 10,
    },
    footerRule: {
      alignSelf: "stretch",
      height: 1,
      backgroundColor: colors.borda,
      marginBottom: 12,
    },
    footerLabel: {
      color: colors.textoSecundarioSuave,
      fontSize: 10,
      fontWeight: "800",
      letterSpacing: 1.2,
    },
    footerEmail: {
      color: colors.texto,
      fontSize: 15,
      fontWeight: "600",
      marginBottom: 5,
    },
    pressed: {
      opacity: 0.7,
    },
  });
