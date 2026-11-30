import { Link, type Href } from "expo-router";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { useAppTheme } from "@/hooks/useAppTheme";
import type { LegalDocumentKey } from "@/constants/legalDocuments";

type Props = {
  active?: LegalDocumentKey;
  compact?: boolean;
};

export function LegalNavigation({ active, compact = false }: Props) {
  const colors = useAppTheme();
  const styles = createStyles(colors);

  return (
    <View
      style={[styles.container, compact && styles.compact]}
      accessibilityRole="navigation"
      accessibilityLabel="Documentos legais"
    >
      <Link href={"/privacidade" as Href} asChild>
        <Pressable
          accessibilityRole="link"
          accessibilityState={{ selected: active === "privacidade" }}
          style={({ pressed }) => [
            styles.link,
            active === "privacidade" && styles.activeLink,
            pressed && styles.pressed,
          ]}
        >
          <Text
            style={[
              styles.text,
              active === "privacidade" && styles.activeText,
            ]}
          >
            Privacidade
          </Text>
        </Pressable>
      </Link>
      <Text style={styles.separator} aria-hidden>
        ·
      </Text>
      <Link href={"/termos-de-uso" as Href} asChild>
        <Pressable
          accessibilityRole="link"
          accessibilityState={{ selected: active === "termos-de-uso" }}
          style={({ pressed }) => [
            styles.link,
            active === "termos-de-uso" && styles.activeLink,
            pressed && styles.pressed,
          ]}
        >
          <Text
            style={[
              styles.text,
              active === "termos-de-uso" && styles.activeText,
            ]}
          >
            Termos de uso
          </Text>
        </Pressable>
      </Link>
    </View>
  );
}

const createStyles = (colors: ReturnType<typeof useAppTheme>) =>
  StyleSheet.create({
    container: {
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "center",
      flexWrap: "wrap",
      gap: 8,
    },
    compact: {
      justifyContent: "flex-start",
      flexShrink: 1,
    },
    link: {
      minHeight: 36,
      justifyContent: "center",
      paddingHorizontal: 5,
      borderRadius: 5,
    },
    activeLink: {
      backgroundColor: colors.superficieVerde,
      paddingHorizontal: 9,
    },
    pressed: {
      opacity: 0.68,
    },
    text: {
      color: colors.textoPositivoSuave,
      fontSize: 13,
      fontWeight: "600",
      textDecorationLine: "underline",
      textDecorationColor: colors.bordaDestaque,
    },
    activeText: {
      color: colors.texto,
      textDecorationLine: "none",
    },
    separator: {
      color: colors.textoSecundarioSuave,
      fontSize: 13,
    },
  });
